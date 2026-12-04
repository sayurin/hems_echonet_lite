# HEMS Echonet Lite Integration for Home Assistant

[![HACS](https://img.shields.io/badge/hacs-default-blue)](https://hacs.xyz/)
[![Quality Scale](https://img.shields.io/github/manifest-json/quality_scale/sayurin/hems_echonet_lite?filename=custom_components/echonet_lite/manifest.json&label=quality+scale&color=mediumpurple)](https://www.home-assistant.io/docs/quality_scale/)
[![License](https://img.shields.io/github/license/sayurin/hems_echonet_lite)](https://github.com/sayurin/hems_echonet_lite/blob/master/LICENSE)
[![Version](https://img.shields.io/github/v/release/sayurin/hems_echonet_lite)](https://github.com/sayurin/hems_echonet_lite/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/sayurin/hems_echonet_lite/latest/total)](https://github.com/sayurin/hems_echonet_lite/releases/latest)
[![Starts](https://img.shields.io/github/stars/sayurin/hems_echonet_lite?style=flat&color=gold)](https://github.com/sayurin/hems_echonet_lite)
[![Sponsor](https://img.shields.io/github/sponsors/sayurin?color=darksalmon)](https://github.com/sponsors/sayurin)

[English](README.md)

[pyhems](https://github.com/sayurin/pyhems) を使用した Home Assistant 向け ECHONET Lite インテグレーションです。UDP マルチキャストを介してローカルネットワーク上の ECHONET Lite 対応機器と通信します。クラウド不要、アカウント不要、API キー不要です。

## ユースケース

- エアコンをリモートまたはオートメーションで制御し、状態を監視する
- 太陽光発電システムの発電量や蓄電池の充電量を監視する
- 電力の安い深夜に沸き上げるようにエコキュートをスケジュール制御する
- 時刻や在宅状態に応じて電気錠を施錠・開錠する
- 日射量やスケジュールに応じて電動ブラインドやシャッターを開閉する
- 環境条件やスケジュールに応じて照明を制御する

## 対応機器

デバイスクラスは、検出されると自動的に処理されます。

- **検証済み** — 実機で動作確認済みです。
- **その他** — 実機で未検証のため、機器によっては正しく動作しない場合があります。

### 検証済みデバイスクラス

| クラスコード | 機器 | HA プラットフォーム |
|------------|------|------------------|
| 0x0130 | 家庭用エアコン | Climate |
| 0x0135 | 空気清浄機 | Fan |
| 0x0263 | 電動雨戸・シャッター | Cover |
| 0x026B | 電気温水器 | Water Heater |
| 0x026F | 電気錠 | Lock |
| 0x0272 | 瞬間式給湯器 |
| 0x0273 | 浴室暖房乾燥機 |
| 0x0279 | 住宅用太陽光発電 |
| 0x027B | 床暖房 |
| 0x027D | 蓄電池 |
| 0x027E | 電気自動車充放電器 |
| 0x0280 | 電力量メータ |
| 0x0281 | 水流量メータ |
| 0x0282 | ガスメータ |
| 0x0287 | 分電盤メータリング |
| 0x0290 | 一般照明 | Light |
| 0x0291 | 単機能照明 | Light |
| 0x02A3 | 照明システム | Light |
| 0x02A5 | マルチ入力PCS |
| 0x02A6 | ハイブリッド給湯機 |
| 0x03B7 | 冷蔵庫 |
| 0x03B8 | オーブンレンジ |
| 0x03BB | 炊飯器 |
| 0x05FD | スイッチ（JEM-A/HA端子対応） |
| 0x05FF | コントローラ |

## 対応機能

### Climate — 家庭用エアコン（0x0130）

- **運転モード**: オフ、自動、冷房、暖房、除湿、送風
- **風速**: 自動、弱（レベル 1）〜強（レベル 8）、9 段階
- **風向**: オフ、上下、左右、上下左右
- **温度**: 0〜50°C、1°C 刻み

### Fan — 空気清浄機 / 換気扇（0x0133、0x0134、0x0135）

- **風速**: 8 段階をパーセンテージにマッピング
- **プリセットモード**: 自動、手動

### Water Heater — 電気温水器（0x026B）

運転状態（EPC 0x80）、運転モード（EPC 0xB0）、目標温度（EPC 0xB3）を 1 つのエンティティに集約します。

- **運転モード**: `auto`（自動沸き上げ）、`manual`（手動沸き上げ）、`manual_off`（手動停止 / 外出）、`off`
- **目標温度**: EPC 0xB3 によるセット（機器の MRA 定義から導出した範囲、1°C 刻み）
- **現在温度**: 実測湯温（EPC 0xC1）— 単独センサーエンティティとしても公開

### Lock — 電気錠（0x0260、0x0261、0x0263〜0x0265、0x026F）

- **電気錠（0x026F）**: 主錠（EPC 0xE0）と、読み取り可能な副錠（EPC 0xE1）は別々のエンティティです。主錠の unique ID は維持されますが、状態は主錠のみを示します。両方の施錠を条件とするオートメーションでは、両エンティティを確認してください。主錠は機器のアラーム（EPC 0xE5）をジャム状態として表示します。
- **Cover の電気錠**: ブラインド、シャッター、門、窓の電気錠設定（EPC 0xE5）が読み取り可能な場合、別の Lock エンティティとして公開します。
- **アクセス**: 単一 EPC の電気錠には GET 対応が必要で、SET のみのプロパティは公開しません。GET のみの場合は状態を表示しますが、書き込みはエラーになります。SET の受理値はキャッシュされますが、それだけでは物理的な施錠・解錠の完了を確認できません。

### Cover — 電動ブラインド・シャッター・門・窓・玄関ドア（0x0260、0x0261、0x0263〜0x0266）

- **コマンド**: EPC 0xE0 が書き込み可能な場合に開く、閉じる、停止を利用できます。
- **開度制御**: EPC 0xE0、0xE1、0xE9 の書き込みが必要です。0 は全閉、1〜100 は目標値と選択開閉を同時送信します。ECHONET Lite は処理順を保証しないため、機器が以前の目標値で動作する場合があります。一部の書き込みに失敗した場合、成功分は戻さずエラーを通知します。
- **開度と状態**: 全開・全閉には EPC 0xEA を優先し、それ以外は EPC 0xE1 を表示します。動作中の E1 は目標値の場合があります。E1=0 は全閉に最も近い位置を示すため、全閉でないと分かる場合は 1%、それ以外は不明とします。
- **チルト**（EPC 0xE2）: 0〜100% を 0〜180° に対応させます。両端が閉、90° が開です。

### Light — 照明（0x0290、0x0291、0x02A3、0x02A4）

| 機能 | 0x0290 一般 | 0x0291 単機能 | 0x02A3 システム | 0x02A4 拡張 |
|------|:-:|:-:|:-:|:-:|
| オン / オフ | ✓ | ✓ | ✓ | ✓ |
| 明るさ（EPC 0xB0、0〜100%） | ✓ | ✓ | ✓ | ✓ |
| 色温度（EPC 0xB1） | ✓ | — | — | — |
| 照明モードエフェクト（EPC 0xB6） | ✓ | — | — | — |

**色温度プリセット**（0x0290 のみ）: 電球色（2700 K）、白色（4000 K）、昼白色（5000 K）、昼光色（6500 K）。任意のケルビン値は最も近いプリセットに丸められます。

**照明モードエフェクト**（0x0290 のみ）: `auto`、`normal`（主照明）、`night`（常夜灯）、`color`（カラー照明）。

### 汎用エンティティプラットフォーム

その他すべてのプロパティは、ECHONET Lite プロパティ定義に基づいて自動マッピングされます。

| 条件 | 書き込み可能 | 読み取り専用 |
|------|-----------|------------|
| 2 値 enum | Switch | Binary Sensor |
| 3 値以上 enum | Select | Sensor（enum） |
| 1 値 enum | Button | — |
| 数値 | Number | Sensor |

### 日時・時間量

platformは定義のreadable / writableで固定し、実機のset_epcsでは切り替えません。
書き込み可能な単体の暦日・日時・時刻はdate / datetime / timeとして公開します。
読み取り専用の定義では暦日と日時をDATE / TIMESTAMP sensorとし、時刻は対象外です。
実機がGETのみでも別platformやsensor用翻訳は追加せず、書込時にSET対応を確認します。
時間量はDURATIONのnumber / sensorとし、
2バイトなら分、3バイトなら秒を使います。表現できない精度は丸めず拒否します。

clockを除くreadonlyの「正常日時値 + 特殊状態」oneOfはsensor単独で公開し、
特殊状態はunknownとします。writable oneOfとobject / array内の日時は公開せず、
補助switchや復元用の記憶領域は追加しません。ノードプロファイルの日時は公開しません。

日時はHA全体のtimezoneで解釈し、zone / areaの配置は不要です。
timezone変更時はキャッシュを再解釈しますが、機器の時計を書き換えません。
DSTで存在しない・一意でない日時は読取時unknown、書込時エラーとします。
暦日・時刻・時間量はtimezone補正しません。

## メーカー独自拡張機能

ECHONET Lite 仕様の範囲を超えて、特定のメーカー向けにプロパティ定義が追加されています。機器のメーカーコードが一致した場合に自動的に適用されます。

### シャープ — 空気清浄機（0x0135）

シャープの空気清浄機は、メーカー独自の EPC 0xF1 を通じて追加の環境データを公開します。シャープの機器が検出されると、以下のセンサーエンティティが追加されます。

| エンティティ | 単位 | 説明 |
|------------|------|------|
| 明るさ | — | 明るい / 暗い |
| Temperature（温度） | °C | 本体内部で計測した室温 |
| Humidity（湿度） | %RH | 本体内部で計測した相対湿度 |
| PM2.5 | µg/m³ | 粒子状物質濃度 |

### シャープ — 住宅用太陽光発電（0x0279）

シャープの太陽光発電システムは、メーカー独自の EPC を通じてストリング単位の入力データを公開します。シャープの機器が検出されると、以下のセンサーエンティティが追加されます。

| エンティティ | 単位 | EPC |
|------------|------|-----|
| 入力電圧 1〜4 | V | 0xF2 |
| 入力電流 1〜4 | A | 0xF3 |
| 入力電力 1〜4 | W | 0xF4 |

### ニチコン — マルチ入力PCS（0x02A5）

ニチコンのトライブリッドは、メーカー独自の EPC を通じて系統との電力授受と宅内消費のデータを公開します。ニチコンの機器が検出されると、以下のセンサーエンティティが追加されます。

| エンティティ | 単位 | EPC |
|------------|------|-----|
| 系統瞬時電力 | W | 0xF5 |
| 宅内消費瞬時電力 | W | 0xF5（2 番目の値） |
| 積算買電電力量 | kWh | 0xF6 |
| 積算売電電力量 | kWh | 0xF6（2 番目の値） |

### シャープ — コントローラ（0x05FF）

シャープのホームエネルギーコントローラは、メーカー独自の EPC を通じて系統の売買電データを公開します。シャープの機器が検出されると、以下のセンサーエンティティが追加されます。

| エンティティ | 単位 | EPC |
|------------|------|-----|
| 瞬時売電電力 | W | 0xF2 |
| 瞬時買電電力 | W | 0xF3 |
| 積算売電電力量 | Wh | 0xF4 |
| 積算買電電力量 | Wh | 0xF5 |

## データ更新

インテグレーションはポーリングとイベント駆動更新の両方を使用します。

- **イベント駆動**: プロパティ変化通知（INF フレーム）に対応した機器は、受信直後に状態を即時反映します。
- **適応プロパティポーリング**: 60 秒の基準間隔から開始し、応答遅延と失敗回数に応じて機器ごとに間隔を調整します。
- **高頻度レーン**: 瞬時値 EPC は必要に応じて fast poll ループで別スケジュールされます。
- **適応バッチサイズ**: 機器が部分応答を返す場合、学習した上限に基づいて EPC 要求をチャンク化します。
- **実効ポーリング集合**: 無効化された entity はランタイムのポーリング対象から除外されます。
- **機器の再探索**: 1 時間ごとにマルチキャストで再探索するため、新たに参加した機器も自動検出されます。
- **ヘルスモニタリング**: 5 分間 ECHONET Lite フレームを受信しない場合、修復イシューを作成します。

## インストール

### HACS（推奨）

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=sayurin&repository=hems_echonet_lite&category=integration)

1. 上のボタンを選択するか、HACS で **「HEMS Echonet Lite」** を検索します。
2. インテグレーションをインストールします。
3. Home Assistant を再起動します。

### 手動インストール

1. `custom_components/echonet_lite` を Home Assistant の `custom_components` ディレクトリにコピーします。
2. Home Assistant を再起動します。

## 前提条件

- Home Assistant 2026.12.0 以降
- Home Assistant と同一ローカルネットワーク上に ECHONET Lite 対応機器が存在すること
- ネットワーク上で UDP マルチキャストトラフィック（アドレス 224.0.23.0、ポート 3610）が許可されていること
- Home Assistant ホストがマルチホーム構成の場合は、224.0.23.0 へマルチキャストトラフィックを送るルートを設定すること（例: `ip route replace 224.0.23.0/32 dev eth0`）
- コンテナや VM で Home Assistant を実行している場合は、マルチキャストトラフィックが適切に転送されていること（例: Docker の `network_mode: host`）

## 設定

1. **設定 → デバイスとサービス → インテグレーションを追加** を開きます。
2. **「HEMS Echonet Lite」** を検索します。
3. ネットワークインターフェースを選択します。
   - **自動**（`0.0.0.0`）: すべてのインターフェースでリッスン（推奨）
   - **特定の IP**: 特定のネットワークインターフェースにバインド
4. インテグレーションが ECHONET Lite マルチキャストグループ（224.0.23.0:3610）でのリッスンを開始し、機器を自動検出します。

> Home Assistant インストールごとに 1 つのインスタンスのみ許可されます。

### 再設定

ネットワークインターフェースはいつでも **設定 → デバイスとサービス → HEMS Echonet Lite → 再設定** から変更できます。

## 使用例

### スケジュールによるエアコン制御

外出時にエアコンを自動でオフにし、帰宅前に再起動します。

```yaml
automation:
  - alias: "外出時にエアコンをオフ"
    triggers:
      - trigger: state
        entity_id: group.everyone
        to: not_home
    actions:
      - action: climate.turn_off
        target:
          entity_id: climate.living_room_air_conditioner

  - alias: "帰宅前に冷房を開始"
    triggers:
      - trigger: state
        entity_id: group.everyone
        to: home
    actions:
      - action: climate.set_temperature
        target:
          entity_id: climate.living_room_air_conditioner
        data:
          hvac_mode: cool
          temperature: 26
```

### 深夜の割安電力でエコキュートを沸き上げ

電気料金が安い深夜帯に電気温水器を沸き上げるようスケジュール設定します。

```yaml
automation:
  - alias: "深夜に沸き上げ開始"
    triggers:
      - trigger: time
        at: "23:00:00"
    actions:
      - action: water_heater.set_operation_mode
        target:
          entity_id: water_heater.electric_water_heater
        data:
          operation_mode: auto

  - alias: "朝に沸き上げ停止"
    triggers:
      - trigger: time
        at: "06:00:00"
    actions:
      - action: water_heater.set_operation_mode
        target:
          entity_id: water_heater.electric_water_heater
        data:
          operation_mode: manual_off
```

### 就寝時の自動施錠

毎晩決まった時間に電気錠を施錠し、解錠状態だった場合は通知を送ります。

```yaml
automation:
  - alias: "就寝時に自動施錠"
    triggers:
      - trigger: time
        at: "23:30:00"
    conditions:
      - condition: state
        entity_id: lock.front_door
        state: unlocked
    actions:
      - action: lock.lock
        target:
          entity_id: lock.front_door
      - action: notify.mobile_app
        data:
          message: "玄関が施錠されていなかったため、自動的に施錠しました。"
```

### 日没時にブラインドを閉じる

日没に合わせて電動ブラインドを自動で閉じます。

```yaml
automation:
  - alias: "日没時にブラインドを閉じる"
    triggers:
      - trigger: sun
        event: sunset
        offset: "-00:30:00"
    actions:
      - action: cover.close_cover
        target:
          entity_id: cover.living_room_blind
```

## 既知の制限事項

- IPv4 ネットワークのみ対応しています。
- ネットワーク上で UDP マルチキャストが有効になっている必要があります。
- 機器がプロパティマップでアドバタイズしていないプロパティは利用できない場合があります。
- 実機で未検証のデバイスクラスは、正しく動作しない場合があります。
- インストールごとに 1 つのインテグレーションインスタンスのみサポートしています。

## トラブルシューティング

### 機器が検出されない

インテグレーション設定後、機器がまったく表示されない場合。

1. ECHONET Lite 対応機器の電源が入っており、ネットワークに接続されていることを確認します。
2. UDP マルチキャストトラフィック（224.0.23.0:3610）がネットワーク上で許可されていることを確認します。
3. Docker を使用している場合は、コンテナが `network_mode: host` を使用しているか、マルチキャストルーティングが正しく設定されていることを確認します。
4. インテグレーション設定で **自動** の代わりに特定のネットワークインターフェースを選択してみてください。
5. `echonet_lite` または `pyhems` に関するエラーメッセージがないか、Home Assistant ログを確認します。

### 一部の機器が検出されない

一部の ECHONET Lite 機器は表示されるが、他の機器が表示されない場合。

1. 一部の機器は応答に時間がかかることがあります。再探索は 1 時間ごとに実行されるため、数分待ってから再確認してください。
2. **設定 → デバイスとサービス → HEMS Echonet Lite → ⋮ → 再読み込み** からインテグレーションを再読み込みしてみてください。
3. 機器が ECHONET Lite に対応しているか確認してください。一部の家電はデフォルトで ECHONET Lite が無効になっており、メーカーのアプリや設定から有効化が必要な場合があります。

### 機器が「使用不可」と表示される

機器は検出されたが、後に「使用不可」と表示される場合。

1. 機器のネットワーク接続と電源状態を確認します。
2. 機器がネットワーク通信を無効にする省電力モードに入っていないか確認します。
3. **設定 → システム → 修復** でインテグレーションが報告している問題がないか確認し、提示された解決手順に従ってください。

### 修復イシュー

インテグレーションは以下の状況で修復イシューを自動作成します。

- **ランタイム非活性**: 5 分間 ECHONET Lite フレームを受信していない — 機器の電源とネットワーク接続を確認してください。
- **ランタイムクライアントエラー**: ネットワークエラーが発生した — 修復フローを使用してサービスを再起動してください。

## インテグレーションの削除

インテグレーションを削除するには、**設定 → デバイスとサービス** を開き、**HEMS Echonet Lite** を選択して **削除** を選びます。

### 個別機器の削除

個々の機器は **設定 → デバイスとサービス → HEMS Echonet Lite → （機器） → 削除** から削除できますが、機器がローカルネットワーク上でアクティブでない場合のみ（インテグレーションから到達不能な場合のみ）削除できます。

機器がまだ検出されている場合（電源が入っており応答している場合）、削除は拒否されます。先に機器の電源をオフにするか、ネットワークから切り離してから再試行してください。

## 謝辞

- [ECHONET コンソーシアム](https://echonet.jp/) — ECHONET Lite 仕様の策定
- [pyhems](https://github.com/sayurin/pyhems) — ECHONET Lite プロトコル処理ライブラリ
