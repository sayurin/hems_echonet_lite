# HEMS Echonet Lite for Home Assistant

[![English](https://img.shields.io/badge/lang-en-lightgrey)](README.md)
[![日本語](https://img.shields.io/badge/lang-ja-blue)](README.ja.md)
[![Validate](https://github.com/sayurin/hems_echonet_lite/actions/workflows/validate.yml/badge.svg)](https://github.com/sayurin/hems_echonet_lite/actions/workflows/validate.yml)
[![License](https://img.shields.io/github/license/sayurin/hems_echonet_lite)](https://github.com/sayurin/hems_echonet_lite/blob/master/LICENSE)
[![Version](https://img.shields.io/github/v/release/sayurin/hems_echonet_lite)](https://github.com/sayurin/hems_echonet_lite/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/sayurin/hems_echonet_lite/latest/total)](https://github.com/sayurin/hems_echonet_lite/releases/latest)
[![Stars](https://img.shields.io/github/stars/sayurin/hems_echonet_lite?style=flat&color=gold)](https://github.com/sayurin/hems_echonet_lite)
[![Sponsor](https://img.shields.io/github/sponsors/sayurin?color=darksalmon)](https://github.com/sponsors/sayurin)

Home Assistant から、家庭内ネットワークに接続された ECHONET Lite 対応機器を操作・監視するインテグレーションです。機器とはローカルネットワーク上で直接通信するため、クラウドサービス、アカウント、API キーは必要ありません。

## インストール前にご確認ください

- Home Assistant **2026.12.0 以降**が必要です。
- 接続したい機器が ECHONET Lite に対応し、Home Assistant と同じローカルネットワークから通信できる必要があります。
- ネットワークで IPv4 の UDP マルチキャスト（`224.0.23.0:3610`）が許可されている必要があります。ゲスト Wi-Fi、VLAN、ルーターの設定などで機器間通信が制限されていると、機器を検出できないことがあります。
- コンテナや仮想マシンで Home Assistant を実行している場合、マルチキャスト通信が通るネットワーク設定が必要です。
- 機器によっては、メーカーの設定やアプリで ECHONET Lite を有効にする必要があります。

## 対応機器と機能

機器を自動検出し、機器が公開している情報や操作機能に応じて Home Assistant のエンティティを作成します。たとえば、次のような機器の状態を監視したり、操作したりできます。

- エアコンの運転、温度、風向・風速
- 空気清浄機の運転
- 電気温水器の運転モード、設定温度、湯温
- 電気錠の施錠状態
- 電動シャッターやブラインドの開閉
- 照明のオン・オフや明るさ
- 太陽光発電、蓄電池、電力量メーターなどの電力情報

実機で動作を確認したデバイスクラスと、対応する専用 Home Assistant platform は次のとおりです。専用 platform がないクラスの欄は空欄です。

| 機器 | クラスコード | 専用 platform |
|------|-------------|---------------|
| 家庭用エアコン | `0x0130` | `climate` |
| 空気清浄機 | `0x0135` | `fan` |
| 電動雨戸・シャッター | `0x0263` | `cover`、錠の情報がある場合は `lock` |
| 電気温水器 | `0x026B` | `water_heater` |
| 電気錠 | `0x026F` | `lock` |
| 瞬間式給湯器 | `0x0272` | |
| 浴室暖房乾燥機 | `0x0273` | |
| 住宅用太陽光発電 | `0x0279` | |
| 床暖房 | `0x027B` | |
| 蓄電池 | `0x027D` | |
| 電気自動車充放電器 | `0x027E` | |
| 電力量メーター | `0x0280` | |
| 水流量メーター | `0x0281` | |
| ガスメーター | `0x0282` | |
| 分電盤メーターリング | `0x0287` | |
| 一般照明 | `0x0290` | `light` |
| 単機能照明 | `0x0291` | `light` |
| 照明システム | `0x02A3` | `light` |
| マルチ入力 PCS | `0x02A5` | |
| ハイブリッド給湯機 | `0x02A6` | |
| 冷蔵庫 | `0x03B7` | |
| オーブンレンジ | `0x03B8` | |
| 炊飯器 | `0x03BB` | |
| JEM-A / HA 端子対応スイッチ | `0x05FD` | |
| コントローラ | `0x05FF` | |

専用 platform で扱わないプロパティや、専用 platform のない機器は、プロパティの値と読み書きの可否に応じて次の汎用 platform にマッピングされます。

| Home Assistant platform | マッピングされるプロパティ |
|-------------------------|---------------------------|
| `sensor` | 読み取り専用の数値・選択肢・暦日・日時・時間量 |
| `binary_sensor` | 読み取り専用のオン・オフ値 |
| `switch` | 書き込み可能なオン・オフ値 |
| `select` | 書き込み可能な複数の選択肢 |
| `number` | 書き込み可能な数値・時間量 |
| `button` | 読み取りできず、書き込み操作が 1 種類のプロパティ |
| `date` | 書き込み可能な暦日 |
| `datetime` | 書き込み可能な日時 |
| `time` | 書き込み可能な時刻 |

これらのエンティティがすべての機器に作成されるわけではありません。実際に作成される platform とエンティティは、機器が公開するプロパティによって異なります。

**クラス単位での実機確認は、すべてのメーカー・型番での動作を保証するものではありません。** 同じ種類の機器でも、利用できる操作や表示される情報は機種によって異なります。上記以外の機器も検出・対応する場合がありますが、実機での動作は確認されていません。

<!-- ha-marketplace:exclude-start -->
## インストール

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=sayurin&repository=hems_echonet_lite&category=integration)

1. 上のボタンを選択するか、**設定 → Marketplace** で **HEMS Echonet Lite** を検索します。
2. **インストール** を選び、表示されたバージョンを確認して確定します。
3. セットアップフローで、機器と通信するネットワークインターフェースを選択します。Home Assistant から再起動を求められた場合は、再起動してから設定を続けてください。
<!-- ha-marketplace:exclude-end -->

## 設定

セットアップフローを閉じた場合は、**設定 → デバイスとサービス → インテグレーションを追加** から **HEMS Echonet Lite** を検索してください。ネットワークインターフェースは通常 **自動**（すべてのインターフェースで待ち受け）を選びます。複数のネットワークインターフェースがある場合は、機器と通信できるものを指定してください。

設定が完了すると、ネットワーク上の機器を自動的に検出します。インテグレーションは Home Assistant ごとに 1 つだけ設定できます。ネットワークインターフェースは、あとからインテグレーションの **再設定** で変更できます。

## プロパティの生データ操作

管理者用の `echonet_lite.get_property` アクションは、機器から EPC を1つ直接読み取り、EDT の生データを `[0, 2, 255]` のようなバイト値の配列として `edt` に返します。EPC は 128～255 の数値で指定します。たとえば `0xF4` は 244 です。機器が読み取り可能として公開するプロパティだけを読み、キャッシュ値で代用しません。

`echonet_lite.set_property` は、利用者が指定した EDT 全体を書き込みます。EDT は 0～255 の整数を要素とする、1～255バイトの配列で指定します。生データの書き込みは初期状態では無効です。あらかじめインテグレーションのオプションで、対象のデバイスと EPC の組み合わせを許可してください。また、機器がその EPC を書き込み可能として公開している必要があります。インテグレーションはバイト列を解釈・加工・マージしません。使用前に、値と機器への影響を確認してください。

読み取りと書き込みは別の通信です。その間にリモコンなどから値が変更されることがあります。SET の受理は意図した動作を保証せず、応答がなくても値が適用されている可能性があります。どちらのアクションも自動再試行しません。

たとえば、オートメーションやスクリプトで EPC `0xF4` を読み取り、結果を保存できます。

```yaml
- action: echonet_lite.get_property
  data:
    device_id: "<デバイスID>"
    epc: 244
  response_variable: property
```

後続のステップで `property.edt` を参照できます。機器固有のプロパティ形式を理解していない場合は、値を変更して書き込まないでください。

書き込む場合は、確認済みの EDT 全体を指定します。

```yaml
- action: echonet_lite.set_property
  data:
    device_id: "<デバイスID>"
    epc: 244
    edt: [0, 2, 255] # 例です。機器に適した確認済みの値を使用してください。
```

## 制限事項

- IPv4 ネットワークのみ対応しています。
- 機器の検出・通信には UDP マルチキャストが必要です。ネットワーク機器や Home Assistant の実行環境がマルチキャストを遮断している場合は利用できません。
- 機器が公開していない情報や、機器側で読み取り・書き込みに対応していない操作は利用できません。
- 機器からの通知と定期的な通信で状態を更新します。応答速度や更新間隔は機器によって異なり、即時反映を保証するものではありません。

## トラブルシューティング

### 機器が検出されない

1. 機器の電源とネットワーク接続を確認します。
2. 機器で ECHONET Lite が有効になっていることを確認します。
3. Home Assistant と機器が同じネットワーク上にあり、UDP マルチキャスト（`224.0.23.0:3610`）が遮断されていないことを確認します。ゲスト Wi-Fi や VLAN を使用している場合は、ネットワーク間の通信設定も確認してください。
4. Home Assistant が複数のネットワークに接続されている場合は、インテグレーションのネットワークインターフェースを変更してみてください。
5. Home Assistant のログと **設定 → システム → 修復** に、このインテグレーションの問題が表示されていないか確認します。

機器が検出されない場合や、対応状況について質問がある場合は、[GitHub の Issues](https://github.com/sayurin/hems_echonet_lite/issues) をご確認ください。問い合わせの際は、機器のメーカー・型番、Home Assistant のバージョン、ネットワーク構成、関連するログを添えてください。

## 削除

Home Assistant の **設定 → デバイスとサービス** から **HEMS Echonet Lite** を選択し、インテグレーションを削除します。HACS からも削除する場合は、先に Home Assistant からインテグレーションを削除してください。

## 関連リンク

- [ECHONET コンソーシアム](https://echonet.jp/)
- [pyhems — ECHONET Lite 通信ライブラリ](https://github.com/sayurin/pyhems)
