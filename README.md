# ARTCAM-991SWIR Control GUI (PySide6)

Artray ARTCAM-991SWIR（SWIRカメラ, USB3）の制御GUIです。Python + PySide6 で実装。
マイルストーン1として **ライブ表示** を提供します。

## 構成
```
swir-camera-control/
├─ SDK-TNIR_SWIR/          … Artray SDK 一式（ArtCamSdk_991SWIR.dll を含む）
├─ swir_gui/
│  ├─ artcam.py            … DLLのctypesラッパー（cdecl, ArtCam_* を定義）
│  ├─ camera.py            … 高レベル制御（open/start/grab/stop/close, 16bit→8bit変換）
│  ├─ main_window.py       … .ui を読み込みUIを制御（QUiLoader + カメラ + QTimer）
│  ├─ main.py              … エントリポイント
│  └─ ui/main_window.ui    … Qt Designer で編集するUIレイアウト
├─ requirements.txt
└─ README.md
```

## セットアップ
> ⚠️ **DLLのビット数に合うPython**を使ってください（64bit DLLなら64bit Python）。不一致だと
> DLLロード時に `OSError`（%1 は有効な Win32 アプリケーションではありません 等）になります。

```
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 実行
```
python -m swir_gui.main
```
（`swir-camera-control` フォルダで実行。IDEの実行ボタン等で `python swir_gui\main.py` と
ファイル単体実行しても動作します。）
- 起動時にSDKを初期化しデバイスを検出、見つかれば自動接続します。
- メニュー **カメラ** で接続を制御:
  - **接続**: 再検出（ホットプラグ対応）して選択中のデバイスへ接続。
  - **切断**: プレビュー停止＋解放。切断中は Start・設定・保存が無効化されます。
  - **デバイス選択**（サブメニュー）: 接続中のカメラを一覧から選んで切替（複数台対応）。
- **Start** でライブ表示、**Stop** で停止。カメラ未接続でも起動はします（クラッシュしません）。
- メニュー **設定 → カメラ設定...** で調整できます（プレビュー中は即反映）。デバイス未検出時は無効。
  - 露光時間 / ゲイン: 設定可能範囲と「反映値（Getした実値）」を表示。露光は実露光時間を
    **ms 単位**で併記（`ArtCam_GetRealExposureTime`）。
  - 上下反転 / 左右反転（ミラー）。
  - ウェイトタイム (ms): カメラの**取得レート**を調整（`ArtCam_SetWaitTime`、最小1）。
    値を大きくすると実測fpsが下がる。ダイアログ内に「実測FPS」も表示。
- メインウィンドウ下部の **表示: [xx fps]** で、画面更新（SnapShotポーリング）のQTimer間隔を
  15/30/60fpsから選べます（カメラ取得レートとは独立）。`fpsLabel` はカメラ実測fps。

### 画像保存（メニュー: ファイル → 画像保存...）
- **データ種別**を選択:
  - 16bit 生データ (SDK): `ArtCam_SaveImage` で PNG/TIFF(16bit)/BMP/JPEG/RAW 保存（解析向け）。
  - 8bit 表示画像 (Qt): オートスケール後の見た目を PNG/JPEG/BMP/TIFF で保存。
- **命名**: 「自動命名（フォルダ＋日時）」または「都度ダイアログで選択」。
- **単発**: 「スナップショット保存（1枚）」。
- **連番**: 枚数・間隔(ms)を指定して開始/停止（動画相当。フォルダにタイムスタンプ連番で保存）。
- 保存先フォルダは自動作成。プレビュー中でも保存可能。

### リアルタイム画像処理（メインウィンドウ「処理:」）
- 取得した**最高bitの生フレーム**（16bit機は `uint16`, 実効12bit）に対してPythonで処理を行い、
  結果を表示（および8bit保存）に反映します。表示は8bit、処理は生16bitで実施。
- 「処理:」コンボで処理を選択（初期は「なし」）。同梱例: 反転 / ガンマ0.5。
- **自作処理の追加**: [swir_gui/processing.py](swir_gui/processing.py) に
  `process(raw: np.ndarray) -> np.ndarray`（2Dグレースケールを返す）を書き、`PROCESSORS` に登録すると
  コンボに現れます。uint8戻り値はそのまま、その他はオートスケールで8bit表示。
- 処理は毎フレーム実行されるため軽量に。重い処理は将来ワーカースレッド化予定。エラー時は生表示に
  フォールバックします。
- 8bit表示保存は「処理後の見た目」を保存します（16bit生(SDK)保存は未処理データ）。

### フレームレートの考え方（重要）
991SWIR(USB)には目標fps直接指定APIが無く、次の2軸で決まります:
- **取得レート**（`ArtCam_Fps`が示す実測）= 露光時間 ＋ ウェイトタイム(ms)（＋クロック/ROI）。
- **表示レート** = GUIの更新間隔（QTimer）。取得より速く回してもフレームは重複するだけ。
実効的な見た目 ≒ min(取得レート, 表示レート)。露光が長いと取得レートの上限が下がります。

## UIの編集（Qt Designer）
`.ui` を直接編集できます。`pyside6-designer` は PySide6 に同梱です。
```
pyside6-designer swir_gui\ui\main_window.ui
```
- コード側は次のオブジェクト名で参照します（変更時は `main_window.py` も合わせてください）:
  `previewLabel`, `startButton`, `stopButton`, `statusLabel`, `fpsLabel`。

## 仕組み（ライブ表示）
1. `artcam.load_dll()` が `SDK-TNIR_SWIR/ArtCamSdk_991SWIR.dll` を動的ロード（cdecl）
2. `ArtCam_Initialize(hwnd)` → `ArtCam_GetDeviceNameW`/`SetDeviceNumber(0)` でデバイス選択
3. Start: `ArtCam_Capture` でストリーム開始
4. QTimer(約33ms)ごとに `ArtCam_SnapShot` で最新フレーム取得 → numpyで16bit→8bit
   オートスケール（1〜99パーセンタイル）→ `QImage(Grayscale8)` → プレビュー表示
5. Stop: `ArtCam_Close` / 終了時: `ArtCam_Release`

## 注意・調整ポイント
- 映像が暗い/白飛びする場合は `camera.py` の `_autoscale`（パーセンタイル）を調整。
- 上下反転する場合は `grab()` の `SnapShot(..., TopDown)` を 1↔0 で切替。
- `GetColorMode` 実値でbppを決めています。SWIRが期待の16bitモノクロか初回に確認してください。

## 今後の予定
- M2: 露光時間・ゲイン・センサー温度の調整UI、表示レベル手動調整
- M3: 静止画保存（PNG/TIFF 16bit）
- M4: 連番保存による記録
