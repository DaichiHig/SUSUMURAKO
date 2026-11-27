import AVFoundation
import Combine
import Foundation
import UserNotifications
import WatchConnectivity

@MainActor
final class WatchLink: NSObject, ObservableObject, WCSessionDelegate, UNUserNotificationCenterDelegate, AVAudioPlayerDelegate {
    @Published private(set) var reachable = false
    @Published private(set) var error: String?
    @Published private(set) var alarmStatus = ""
    @Published private(set) var previewStatus = ""
    @Published private(set) var previewPlaying = false
    @Published private(set) var testingNotification = false
    private var busy = false
    private var pending: [SensorSample] = []
    private var handlingAlarm = false
    private var previewPlayer: AVAudioPlayer?
    private static let notificationTestID = "watchrtm.notification-test"

    override init() {
        super.init()
        UNUserNotificationCenter.current().delegate = self
        if WCSession.isSupported() {
            WCSession.default.delegate = self
            WCSession.default.activate()
        }
    }

    func previewAlarmSound() {
        guard !testingNotification else { return }
        if let player = previewPlayer {
            player.stop()
            previewPlayer = nil
            previewPlaying = false
            previewStatus = "警告音を停止しました"
            return
        }
        guard let url = Bundle.main.url(forResource: "WatchAlarm", withExtension: "wav") else {
            previewStatus = "警告音ファイルが見つかりません"
            return
        }
        do {
            let player = try AVAudioPlayer(contentsOf: url)
            player.delegate = self
            previewPlayer = player
            guard player.play() else {
                previewPlayer = nil
                previewStatus = "警告音の再生を開始できませんでした"
                return
            }
            previewPlaying = true
            previewStatus = "警告音を再生中"
        } catch {
            previewPlayer = nil
            previewStatus = "警告音を開けませんでした"
        }
    }

    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        let playerID = ObjectIdentifier(player)
        Task { @MainActor in
            guard let current = self.previewPlayer, ObjectIdentifier(current) == playerID else { return }
            self.previewPlayer = nil
            self.previewPlaying = false
            self.previewStatus = flag ? "再生完了。聞こえない場合は消音と出力先を確認" : "音の再生が中断されました"
        }
    }

    func testAlarmNotification() async {
        guard !testingNotification, !previewPlaying else { return }
        testingNotification = true
        defer { testingNotification = false }
        alarmStatus = "通知の許可を確認中…"
        let center = UNUserNotificationCenter.current()
        do {
            let allowed = try await center.requestAuthorization(options: [.alert, .sound])
            guard allowed else {
                alarmStatus = "設定でWatch RTMの通知音を許可してください"
                return
            }
            _ = await scheduleAlarmSound(id: Self.notificationTestID, title: "警告通知の試聴",
                                         body: "心拍低下時に使う警告音です")
        } catch {
            alarmStatus = "通知の許可を確認できませんでした"
        }
    }

    private func receiveAlarm(_ data: Data) async -> Bool {
        guard let alarm = try? JSONDecoder().decode(WatchAlarmEvent.self, from: data),
              alarm.expires_at > Date().timeIntervalSince1970 else { return false }
        let id = alarm.id.uuidString
        let key = "watchrtm.lastScheduledAlarm"
        if UserDefaults.standard.string(forKey: key) == id { return true }
        let scheduled = await scheduleAlarmSound(
            id: id,
            title: alarm.test ? "心拍低下アラーム実証" : "心拍低下アラーム",
            body: alarm.test ? "テスト用データによる通知です" : "心拍数が設定した条件まで低下しました",
            expiresAt: alarm.expires_at)
        if scheduled { UserDefaults.standard.set(id, forKey: key) }
        return scheduled
    }

    private func scheduleAlarmSound(id: String, title: String, body: String, expiresAt: Double? = nil) async -> Bool {
        guard !handlingAlarm else {
            if id == Self.notificationTestID { alarmStatus = "ほかの通知を処理中です。もう一度押してください" }
            return false
        }
        handlingAlarm = true
        defer { handlingAlarm = false }

        let center = UNUserNotificationCenter.current()
        let settings = await center.notificationSettings()
        guard settings.authorizationStatus == .authorized, settings.soundSetting != .disabled else {
            alarmStatus = "通知音を許可してください"
            return false
        }
        if let expiresAt, expiresAt <= Date().timeIntervalSince1970 { return false }
        guard Bundle.main.url(forResource: "WatchAlarm", withExtension: "wav") != nil else {
            alarmStatus = "警告音ファイルがありません。Watchアプリを更新してください"
            return false
        }
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        content.sound = UNNotificationSound(named: UNNotificationSoundName(rawValue: "WatchAlarm.wav"))
        center.delegate = self
        do {
            alarmStatus = title + "を通知に登録中…"
            try await center.add(UNNotificationRequest(identifier: id, content: content, trigger: nil))
            if alarmStatus == title + "を通知に登録中…" {
                alarmStatus = title + "を通知に登録しました"
            }
            return true
        } catch {
            alarmStatus = "アラーム通知を登録できませんでした"
            return false
        }
    }

    nonisolated func session(_ session: WCSession, didReceiveMessageData messageData: Data,
                             replyHandler: @escaping (Data) -> Void) {
        Task { @MainActor in
            let scheduled = await self.receiveAlarm(messageData)
            replyHandler(Data([scheduled ? 1 : 0]))
        }
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
                                            willPresent notification: UNNotification,
                                            withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound])
        let title = notification.request.content.title
        Task { @MainActor in
            self.alarmStatus = title + "の表示・通知音を要求しました"
        }
    }

    func live(_ samples: [SensorSample]) {
        pending.append(contentsOf: samples)
        let now = Date().timeIntervalSince1970
        pending.removeAll { $0.kind == .motion && now - $0.t > 0.7 }
        sendPending()
    }

    private func sendPending() {
        guard !busy, !pending.isEmpty else { return }
        let session = WCSession.default
        guard session.activationState == .activated, session.isReachable else {
            pending.removeAll { $0.kind == .motion }
            if queue(pending) { pending.removeAll() }
            return
        }
        let samples = Array(pending.prefix(64))
        let durable = samples.filter { $0.kind == .heart }
        guard let payload = try? JSONEncoder().encode(samples) else { return }
        pending.removeFirst(samples.count)
        busy = true
        session.sendMessageData(payload, replyHandler: { [weak self] reply in
            Task { @MainActor in self?.finish(reply == Data([1]), durable: durable) }
        }, errorHandler: { [weak self] _ in
            Task { @MainActor in self?.finish(false, durable: durable) }
        })
    }

    private func finish(_ accepted: Bool, durable: [SensorSample]) {
        busy = false
        if !accepted, !queue(durable) { pending.insert(contentsOf: durable, at: 0) }
        live([])
    }

    @discardableResult
    func queue(_ samples: [SensorSample]) -> Bool {
        guard !samples.isEmpty else { return true }
        let session = WCSession.default
        guard session.activationState == .activated, session.isCompanionAppInstalled else {
            error = "iPhoneの連携アプリを開いてください"
            return false
        }
        for offset in stride(from: 0, to: samples.count, by: 32) {
            let chunk = Array(samples[offset..<min(samples.count, offset + 32)])
            guard let data = try? JSONEncoder().encode(chunk) else { return false }
            session.transferUserInfo(["samples": data])
        }
        error = nil
        return true
    }

    nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState, error: Error?) {
        let reachable = state == .activated && session.isReachable
        let message = error?.localizedDescription
        Task { @MainActor in
            self.reachable = reachable
            self.error = message
            self.live([])
        }
    }

    nonisolated func sessionReachabilityDidChange(_ session: WCSession) {
        let reachable = session.isReachable
        Task { @MainActor in
            self.reachable = reachable
            self.live([])
        }
    }

    nonisolated func session(_ session: WCSession, didFinish userInfoTransfer: WCSessionUserInfoTransfer, error: Error?) {
        if let message = error?.localizedDescription {
            Task { @MainActor in self.error = message }
        }
    }
}
