# WatchRTM 実機セットアップと接続仕様

論文「Apple Watchのデータを利用した多目的 RTM の開発」の第3節と図2に基づき、Apple Watchの計測値をOpenRTM-aistへ取り込み、他のRTCやPCの連携アプリに提供します。コマンドはリポジトリのルートから実行します。

## Windowsですぐに試す

1. GitHubからリポジトリを取得し、ルートフォルダーを開きます。
2. `Start-Demo-Windows.cmd` をダブルクリックします。初回はPythonライブラリをPyPIから `.deps` にインストールします。OpenRTM-aist 2.1.0のPython版と、インストール時に選択した `python` が必要です。
3. ブラウザーの `http://127.0.0.1:8080/` に心拍、方位、加速度、睡眠、機器コマンドが表示されます。カーテン全開・全閉、照明、心拍低下アラームが合成データで発生します。デモは模擬出力モードで、記録先は `data/demo.sqlite3` です。

デモを起動するたびに合成データを送ります。履歴は `data/demo.sqlite3` に残ります。ポート `8765` と `8080` を使用します。ターミナルで起動する場合は `python -m pip install -r requirements.txt`、`python -m watchrtm --config config.demo.json` を実行し、別のターミナルで `python scripts/demo.py --open-browser` を実行します。

## 論文との対応

```text
Apple Watch   CoreMotion（加速度・方位）＋ HealthKit（心拍・睡眠）
   │ WatchConnectivity
iPhone        SwiftUI転送アプリ
   │ Wi-Fi / WebSocket
PC   OpenRTM-aist 2.1  ┌→ Send               → SwitchBot API → Hub / Curtain・照明
     WatchDataInputRTC → WatchDataAnalyzerRTC
                       └→ ExternalAlarmRTC   → Bluetooth SPP → Arduino Nano / ブザー
```

| RTC | 論文の役割 | データポート |
| --- | --- | --- |
| `WatchDataInputRTC` | WebSocketから取得したデータの最新値を保持し、型別にSQLiteへ記録 | `watchData` 出力 |
| `WatchDataAnalyzerRTC` | 50 Hzの周期実行コンテキストで新規サンプルを読み、条件成立時にコマンドを発行 | `watchData` 入力、`switchbotCommand` と `alarmCommand` 出力 |
| `Send` | SwitchBot API v1.1への署名付き命令に変換 | `command` 入力 |
| `ExternalAlarmRTC` | Bluetooth SPPでArduino Nanoに送信し、応答を確認 | `command` 入力 |

全ポートは `RTC::TimedString` です。PCのダッシュボードと同じデータはローカルの `GET /api/v1/status` から取得できます。睡眠ステージの重複区間を結合して直近24時間の睡眠を計算し、目標に届いた日は登録済みの集中作業を、届かなかった日は軽作業を先に表示します。

## 実機のセットアップ

### 1. PCホスト

Windowsで `Start-Host-Windows.cmd` を開くと、PCホストが起動し、既定のブラウザーでダッシュボードが開きます。このウィンドウを開いたまま使ってください。`config.json` があれば優先し、初回は模擬出力の `config.example.json` を使います。iPhoneに入力するトークンは起動ウィンドウの `iPhone connection token:` に表示されます。SwitchBotの認証情報を渡す場合は、下記のPowerShellから起動してください。

デモを停止し、WatchRTMフォルダーでPowerShellを開きます。`config.example.json` をコピーし、まず `dry_run` を `true` のまま通信を確認します。

```powershell
python -c "import OpenRTM_aist, RTC; print(OpenRTM_aist.__file__)"
python -m pip install -r requirements.txt
Copy-Item config.example.json config.json
$env:WATCHRTM_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(24))"
$env:WATCHRTM_TOKEN
python -m watchrtm --config config.json
```

PCとiPhoneを同じWi-Fiに接続します。PCのLAN側IPv4アドレスは `ipconfig` で確認できます。Windowsが受信許可を表示した場合は、利用するプライベートネットワークでPCのTCP `8765` を許可します。`ws://` ではデータとトークンが平文で流れるため、実データの送信には管理されたLANを使うか、信頼できる証明書を `tls_cert` と `tls_key` に設定して `wss://` を利用します。ブラウザーダッシュボードはPCのループバックに限定しています。

### 2. Apple WatchとiPhone

1. MacのXcodeで `apple/WatchRTM.xcodeproj` を開きます。対象はiOS 17以降とwatchOS 10以降です。
2. `apple/Identifiers.xcconfig` の `PHONE_BUNDLE_ID` を開発チーム固有の値に変更します。両ターゲットの **Signing & Capabilities** で同じApple Developer Teamを選び、Watch側のHealthKitを確認します。Watch側のBundle IDとiPhoneへの関連付けは `PHONE_BUNDLE_ID` から設定されます。
3. `WatchRTM iPhone` スキームでペアリング済みの実機iPhoneにビルド・実行し、Watch側にもアプリをインストールします。iPhoneアプリで `ws://<PCのIP>:8765/watch` と `WATCHRTM_TOKEN` を入力し、「転送を開始」します。iPhoneのローカルネットワークアクセスを許可します。
4. Watchで「計測を開始」を押し、HealthKitの心拍読み取りとワークアウト利用を許可します。ワークアウトセッション中にCoreMotionと心拍の取得を継続します。Watchで「睡眠ログを送信」を押すと、読み取りを許可した直近48時間のApple WatchのHealthKit睡眠レコードを送信します。睡眠記録には事前にApple Watchの睡眠計測設定が必要です。
5. PCダッシュボードで加速度と心拍の受信を確認し、時計画面を閉じた状態でも継続するか確認します。展示中はiPhoneアプリを前面に置くと再接続が安定しやすくなります。iOSのバックグラウンド実行には時間制限があり、心拍と睡眠はiPhoneの送信キューから再送し、古い加速度は破棄します。

### 3. SwitchBotとArduino Nano

- **SwitchBot Curtain / Curtain 3**。Hubのクラウド連携を有効にし、`output.curtain_id` に登録済みのデバイスIDを設定します。PowerShellの `SWITCHBOT_TOKEN` と `SWITCHBOT_SECRET` にSwitchBot APIの値を入れてホストを起動します。腕を指定方位に向け、正方向の横振りで全開、負方向で全閉です。論文で具体例として説明される上下動による照明調光は、対応するColor Bulb等の `output.light_id` と `rules.light_enabled: true` を設定します。正方向で増光、負方向で減光です。明るさは `bright_percent` と `dim_percent` で設定します。
- **Arduino Nano（クラシック / ATmega328P）**。Arduino IDEで `arduino/ExternalAlarm/ExternalAlarm.ino` を書き込みます。外付けのBluetooth Classic SPPモジュール（例 HC-05）をデータモード、UART 9600 baudで使用します。モジュールTX→Nano D2、Nano D3→モジュールRX、GND共通です。モジュールRXが3.3 V系ならD3の5 V信号を適切にレベル変換し、モジュール電源は使用する基板仕様に合わせます。D9には適切な定格のパッシブ圧電ブザーを接続します。電流の大きいブザーはトランジスター等のドライバーを介します。PCでペアリングし、**送信側SPP COMポート**を `output.serial_port`（例 `COM7`）に指定します。USB書き込み用のCOMポートとは別です。
- 実機出力は `output.dry_run` を `false` にしてホストを再起動すると有効になります。SwitchBotのAPI受理とカーテン動作の完了は別なので、最後まで動くことを目視確認します。アラームは、運転を伴わない展示・机上検証用の心拍低下通知です。心拍だけで眠気や覚醒状態を判定する用途に使えません。

### カーテン3をHubなしで動かす（Windows Bluetooth）

**レールへの取り付けなしで動作確認する場合**は、`output.dry_run` を `true` に設定します。`Check-Curtain3-Windows.cmd` を開き、`Bluetooth OK` と表示されれば、設定したカーテン3本体がBluetoothの状態照会に応答しています。この照会は校正前でも実行でき、モーターを動かしません。Apple Watchを使う場合はPCホストの操作者がジェスチャーを行い、PCダッシュボードの「機器へのコマンド」に「全開」「全閉」が「模擬出力」で記録されることを確認します。合成データで試す場合は、PCホストを止めて `Start-Demo-Windows.cmd` を開きます。

SwitchBot純正アプリで本体をレールに取り付けた状態で移動距離を調節し、純正アプリで全開・全閉を確認します。PCをBluetoothの届く場所に置き、WatchRTMフォルダーのPowerShellで実行します。

```powershell
python -m pip install --target .\.deps -r .\requirements-ble.txt
$env:PYTHONPATH = "$((Resolve-Path .\.deps).Path);$env:PYTHONPATH"
python -m watchrtm.curtain_ble
```

Windows x64のPython 3.13を使用します。`config.json` に個体情報を設定した後は `Check-Curtain3-Windows.cmd` でも状態照会を実行できます。

スキャンは読取り専用です。操作する個体のBLE MACを純正アプリのデバイス情報と照合し、`calibrated=True` を確認してください。`config.json` の `output.curtain_ble_address` に **完全なBLE MACアドレス** を入れます。この項目を指定すると、そのカーテンはBluetooth経由で全開・全閉します。カーテンのクラウド認証情報は不要です。まず `dry_run: true` でジェスチャーを確認します。続いて `dry_run: false` に切り替えてホストを再起動し、開・閉を一回ずつ試します。新しい接続トークンが表示された場合はiPhoneに入力します。ダッシュボードの「受理」は機器から応答が返ったことを示します。全開・全閉の到達は実機で確認します。

未校正、動作中、または別の機器と通信中のカーテンには、開閉命令の送信を見合わせます。送信中に応答が途切れた場合は、機器の位置を確認してからもう一度試します。 [カーテン3の公式BLE仕様](https://github.com/OpenWonderLabs/SwitchBotAPI-BLE/blob/latest/devicetypes/curtain3.md)

### 4. ジェスチャーと心拍を調整する

静止時の腕の方位をダッシュボードで読み、`heading_deg` と `heading_tolerance_deg` を調整します。磁北基準が利用できないWatchではセッション開始時が方位の基準です。装着側とWatch本体の向きによって横方向の符号が変わるため、模擬出力モードで開閉を確認します。加速度は重力成分を除いた `g` 単位で、カーテンはWatchのX軸を水平面に投影した成分、照明は上下成分を使います。一度静止域に戻してから次のコマンドを受け付けます。

心拍低下通知は直近の閾値超えサンプルの中央値（最低3件）からの低下量と絶対閾値を併用します。既定は `55 bpm` 以下かつ `12 bpm` 以上の低下が新しい計測値で2回連続した場合です。加速度・心拍の判定閾値、クールダウン、睡眠目標、照明機種、SPPモジュール、配線ピン、アラーム鳴動時間は論文に記載がなく、この実装で選んだ初期設定です。

## Apple Watch本体の心拍低下アラームを机上で実証する

論文の構成ではArduino Nanoから外部アラームを鳴らします。`output.watch_alarm: true` を選ぶと、同じOpenRTMの心拍低下判定をiPhone経由でApple Watchに送り、Watchアプリが通知音付きの通知を登録します。`watch_alarm` の既定値は `false` です。この実証は心拍低下の通知を確認するためのもので、心拍値から眠気の有無を診断するものではありません。実証は運転を伴わない場所で行います。

1. MacのXcodeで `apple/WatchRTM.xcodeproj` を開き、iPhone・Apple Watchアプリを両方の実機へビルドします。iPhoneのWatch RTMとApple WatchのWatch RTMを開きます。
2. 既存のPCホストまたはデモを停止し、WindowsのWatchRTMフォルダーで `Start-Host-Windows.cmd config.watch-alarm-demo.json` を実行します。この設定は、通常とは別のデータベースを使い、Watch通知だけを実機出力します。iPhoneに起動時の接続トークンを入力します。
3. Watchの消音モードを解除します。Watch RTMの「警告音を試す」は収録音を直接再生し、「警告通知を試す」は心拍低下時と同じ通知経路で音を鳴らします。通知の初回確認では許可を選びます。どちらもPCやiPhoneからの転送は不要です。通知音を確認したら「計測を開始」を押し、両方のアプリを前面にしてPCダッシュボードにデータが届いたことを確認します。
4. PCダッシュボードで **「心拍低下テストを送る」** を押します。初期設定では内部のテストデータを `80 → 80 → 80 → 52 → 52 bpm` と変化させます。Watchの通知音を実際に聞き、履歴が **「鳴動（テスト）／Watch通知登録済み」** になることを確認します。音量や触覚はApple Watchの通知設定に従います。この履歴はアプリが通知を登録した証拠です。テスト値は心拍ログには入らず、実測の判定基準も変更しません。

既定の実測判定は、55 bpm以下かつ基準から12 bpm以上低い測定値が2回続いたときです。閾値を確認するために実際の心拍を下げる操作は不要です。

## OpenRTP / RTSystemEditorと接続仕様

既定起動では4 RTCを自動生成・接続・活性化します。GUIで接続する場合はOpenRTMのネームサーバーを同じPCの `127.0.0.1:2809` で起動し、`python -m watchrtm --config config.json --rtm-config rtc.nameserver.conf --manual` を実行します。RTSystemEditorで名前サーバーを追加し、表のポートを `corba_cdr`・`push`・`flush` でつなぎ、出力RTC、解析RTC、入力RTCの順に活性化します。自動接続時も `--rtm-config rtc.nameserver.conf` を指定すると、同じPCのRTSystemEditorから構成を確認できます。

| インターフェース | ペイロード |
| --- | --- |
| iPhone → `WS /watch` | テキストJSON `{"v":1,"id":"<batch UUID>","samples":[...]}`。LANでは `Authorization: Bearer <token>`。1～96件。SQLiteコミット後 `{"v":1,"ack":"<batch UUID>","stored":件数}` を返信 |
| 共通サンプル | `id` UUID、`kind`、`t` Unix時刻（秒）。`motion` は `ax`、`ay`、`az`、`lateral`、`vertical`（g）、`yaw`（°）、`frame`（`magnetic` / `relative`）。`heart` は `bpm`。`sleep` は `start`（秒）、`stage`（HealthKit値）、`t`（終了時刻） |
| `watchData` | `{"v":1,"latest":{"motion":{...},"heart":{...},"sleep":{...}},"samples":[...]}`。`latest` は型ごとの最新値、`samples` は当該周期の新規受信分 |
| RTCの機器コマンド | `v`、`id`、`target`、`action`、`t`、`sample_id` を含むJSON。アクションは `open`、`close`、`bright`、`dim`、`ring` |
| PC → SPP | `ALARM <uuid>\n` を送信し `OK <uuid>\r\n` を待機 |

## 検証

`python -m unittest discover -s tests -v` は、インストール済みのOpenRTM-aistを使用します。WebSocket認証、データ検証と重複排除、50 Hzの実行コンテキスト、カーテン・照明命令、心拍低下通知の中継用API、睡眠集計を確認します。BLEのテストでは、未校正・動作中のカーテンへの送信を防ぐ条件も確認します。ArduinoファームウェアはArduino AVR core 1.8.6でATmega328P向けのコンパイル・リンクを確認済みです。物理的な開閉や通知の鳴動は、利用する環境で実機確認が必要です。

## 公式資料

- [OpenRTM-aist 2.1.0のダウンロード](https://openrtm.org/en/download/)
- [Apple Watchのワークアウトアプリ](https://developer.apple.com/documentation/healthkit/build-a-workout-app-for-apple-watch)
- [Watch Connectivityでの転送](https://developer.apple.com/documentation/watchconnectivity/transferring-data-with-watch-connectivity)
- [SwitchBot API v1.1](https://github.com/OpenWonderLabs/SwitchBotAPI)
- [Arduino Nano](https://docs.arduino.cc/hardware/nano/)
