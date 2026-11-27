# Apple Watchのデータを利用した多目的RTMの開発

RTミドルウェアコンテスト2026応募作品「WatchRTM」です。Apple Watchで取得した腕の加速度・方位、心拍数、睡眠記録をiPhone経由でPCに送り、OpenRTM-aistのRTCで処理します。腕のジェスチャーからカーテンを開閉し、照明を調光します。心拍低下の条件を満たすと、Arduino Nanoの外部アラームまたはApple Watchの通知に出力します。PCのダッシュボードでは計測値、睡眠時間に応じた作業の優先度、機器コマンドの履歴を確認できます。

WatchアプリはCore MotionとHealthKitで計測し、WatchConnectivityでiPhoneへ転送します。iPhoneはWebSocketでPCへ中継します。PC上のRTCを差し替えたり追加したりできるよう、データと機器コマンドを `RTC::TimedString` のJSONとして扱います。

## 開発環境と使用機器

| 部分 | 環境・言語 | 使用機器・ライブラリ |
| --- | --- | --- |
| RTミドルウェア | Windows、Python 3.13、OpenRTM-aist 2.1.0-RELEASE Python版 | PC、omniORB、SQLite、websockets |
| 計測・転送アプリ | macOSのXcode、Swift / SwiftUI、watchOS 10以降、iOS 17以降 | Apple Watch、ペアリング済みiPhone、Core Motion、HealthKit、WatchConnectivity |
| PCダッシュボード | HTML / CSS / JavaScript | Webブラウザー |
| 機器出力 | Python、Arduino C++ | SwitchBot Curtain 3（HubなしBLEまたはHub経由のAPI）、対応照明、Arduino Nano（ATmega328P）、外付けSPPモジュールとブザー |

[OpenRTM-aist 2.1.0公式ダウンロード](https://openrtm.org/en/download/)

## 開発したRTC

4つのRTCを本作品で実装しました。共通基盤にはOpenRTM-aist Python版の `DataFlowComponentBase`、データポート、実行コンテキストを、構成の確認にはOpenRTPのRTSystemEditorを利用します。

| RTC | 役割 |
| --- | --- |
| `WatchDataInputRTC` | WebSocket経由で取り込んだ計測値を記録し、`watchData` 出力に渡す |
| `WatchDataAnalyzerRTC` | 50 Hzの周期実行で新規サンプルを評価し、ジェスチャーや心拍低下に応じたコマンドを出力する |
| `Send` | SwitchBotの開閉・調光コマンドを処理する。Curtain 3のBLE制御はHub不要 |
| `ExternalAlarmRTC` | Arduino NanoへBluetooth SPPで通知するか、iPhone経由でWatchの通知を要求する |

[RTCの接続とメッセージ形式](docs/setup.md#openrtp--rtsystemeditorと接続仕様) · [RTC実装](watchrtm/rtc.py)

## Windowsでデモを動かす

1. OpenRTM-aist 2.1.0のPython版をインストールし、`python -c "import OpenRTM_aist, RTC"` が成功することを確認します。
2. リポジトリを取得し、ルートで `Start-Demo-Windows.cmd` を実行します。初回はPython依存パッケージの取得にネット接続が必要です。
3. PCのブラウザーで `http://127.0.0.1:8080/` を開き、計測値と機器コマンドが表示されることを確認します。

デモはApple WatchとSwitchBotなしで再現できます。合成の心拍・加速度・睡眠データが実際のWebSocketとRTCを通り、カーテンの開閉、照明調光、アラームの命令が模擬出力として表示されます。実機テストでは、PCの履歴と実際の鳴動・動作をそれぞれ確認します。

## 関連ドキュメント

- [再現デモと確認項目](docs/demo.md)
- [実機セットアップ、RTCの接続、通信仕様](docs/setup.md)
- [iPhone・Watch用のXcodeプロジェクト](apple/WatchRTM.xcodeproj/project.pbxproj)
- [Arduino Nano用スケッチ](arduino/ExternalAlarm/ExternalAlarm.ino)
- [動作確認に使うテスト](tests/)

心拍低下通知は机上実証用です。実証は運転を伴わない環境で行います。
