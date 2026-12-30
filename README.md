# prompt-builder-8gb

ボタンと自由入力でプロンプトを組み立てて、その場で ComfyUI に生成させるローカルの Web 画面です。
8 GB の VRAM の GPU で動くように、モデル・解像度・手順を絞ってあります。

![ボタンを選ぶとプロンプトができ、絵が並ぶ（紹介動画。実際の画面は下）](docs/images/demo.gif)

- **絵（Animagine XL 4.0）**：Danbooru 風のタグを並べ、強さ（`(tag:1.2)`）も ＋／− で変えられる
- **絵（FLUX.2 klein 4B）**：文章で書く。参照画像を入れると「同じ人物で別の場面」
- **動画（Wan2.2 TI2V-5B GGUF Q5_K_M）**：最初のコマの画像から 2〜3 秒の動画。往復（ピンポン）版も作れる

[English below](#english)

## スクリーンショット

絵（Animagine）：ボタンを押すと、右の「できたプロンプト」がその場で組み上がります（大人の指定と年齢の否定語はサーバーが必ず足します）。

![Animagine モードの画面](docs/images/ui-anima.png)

絵（klein）：同じボタンが文章になります。参照画像を入れると「同じ人物で別の場面」の文になります。

![klein モードの画面](docs/images/ui-klein.png)

ギャラリー：作った絵と動画。「この絵を動画に」「klein に」で次の生成に回せます。

![ギャラリー](docs/images/ui-gallery.png)

## 例 / Examples

下の絵はすべて、このツールで生成したものです（架空の大人の人物。実在の人物・既存のキャラクターではありません）。
All images below were generated with this tool (fictional adults; no real people or existing characters).

![例の一覧 / example grid](docs/images/examples-grid.jpg)

| # | 場面 / scene | モード / mode | モデル / model |
|---|---|---|---|
| 1 | オフィス / office | anima | Animagine XL 4.0 |
| 2 | バリスタ / barista | anima | Animagine XL 4.0 |
| 3 | 着物と桜 / kimono, cherry blossoms | anima | Animagine XL 4.0 |
| 4 | 山歩き / hiking | anima | Animagine XL 4.0 |
| 5 | シェフ / chef | anima | Animagine XL 4.0 |
| 6 | ステージで歌う / singing on stage | anima | Animagine XL 4.0 |
| 7 | 雪の街 / winter coat in snow | anima | Animagine XL 4.0 |
| 8 | 雨の日 / rainy day | anima | Animagine XL 4.0 |
| 9 | アトリエ / painter's studio | anima | Animagine XL 4.0 |
| 10 | ゲーム / gaming at a desk | anima | Animagine XL 4.0 |
| 11 | 研究室 / science lab | klein | FLUX.2 klein 4B (fp8) |
| 12 | 花屋 / florist | klein | FLUX.2 klein 4B (fp8) |
| 13 | 木工の工房 / woodworking shop | anima | Animagine XL 4.0 |
| 14 | 夕方の川べり / riverside at sunset | anima | Animagine XL 4.0 |
| 15 | 温室 / greenhouse | anima | Animagine XL 4.0 |
| 16 | 湖畔のキャンプ / camping by a lake | anima | Animagine XL 4.0 |

1 枚ずつの絵は [docs/images](docs/images) にあります（`example-01-office.jpg` …）。どれも 832×1216 で生成し、README 用に縮小しています。
Individual images are in [docs/images](docs/images); all were generated at 832×1216 and resized for the README.

klein の参照画像：左の絵（anima）を参照に「同じ人物で、雨の街・紺のレインコート・透明な傘」と指定した例（右）。
klein with a reference image: the left image (anima) used as the reference for "same person, rainy street, navy raincoat, clear umbrella" (right).

![klein の参照画像の例](docs/images/example-klein-reference.jpg)

Wan2.2：上の左の絵を最初のコマにした 49 コマ（約 2 秒）の動画から、12 コマおきに抜き出したもの（まばたき→首をかしげる）。
Wan2.2: frames (every 12th) from a 49-frame (about 2 s) clip that uses the left image above as its first frame (blink, then a small head tilt).

![Wan2.2 の動画のコマ](docs/images/example-wan-frames.jpg)

## 必要なもの

| もの | 説明 |
|---|---|
| GPU | NVIDIA・VRAM 8 GB 以上（`nvidia-smi` が使えること） |
| メモリ | 空きコミット（物理メモリ＋ページファイル）が 14 GiB（Animagine）／20 GiB（klein・Wan）以上 |
| Python | 3.10 以上（画面のサーバーは標準ライブラリだけで動く。3.12 で確認） |
| ComfyUI | FLUX.2 と Wan2.2 に対応した新しい版（[ComfyUI](https://github.com/comfyanonymous/ComfyUI)） |
| ComfyUI-GGUF | Wan の GGUF を読むカスタムノード（下を参照） |
| ffmpeg | 任意。往復（ピンポン）版を作る時だけ使う。PATH に置くか `config.json` の `ffmpeg` に書く |

Node.js は要りません。確認したのは Windows 11 です（Linux は未確認）。

### モデル（重みはこのリポジトリに入っていません）

各自で公式のページから入手し、ライセンスを読んで同意したうえで ComfyUI の `models` の下に置いてください。

| モード | ファイル名 | 置き場（`ComfyUI/models/` の下） | 入手先 | ライセンス（モデルカードの表記） |
|---|---|---|---|---|
| anima | `animagine-xl-4.0.safetensors` | `checkpoints/` | [cagliostrolab/animagine-xl-4.0](https://huggingface.co/cagliostrolab/animagine-xl-4.0) | CreativeML Open RAIL++-M（`openrail++`）。利用制限の条項あり |
| klein | `flux-2-klein-4b-fp8.safetensors` | `diffusion_models/` | [black-forest-labs/FLUX.2-klein-4b-fp8](https://huggingface.co/black-forest-labs/FLUX.2-klein-4b-fp8)（元：[FLUX.2-klein-4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B)） | Apache-2.0 |
| klein | `qwen_3_4b.safetensors` | `text_encoders/` | [Comfy-Org/Flux-2-Klein-4B](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B)（`split_files/text_encoders/`。元：[Qwen/Qwen3-4B](https://huggingface.co/Qwen/Qwen3-4B)） | Apache-2.0 |
| klein | `flux2-vae.safetensors` | `vae/` | [Comfy-Org/Flux-2-Klein-4B](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B)（`split_files/vae/`） | リポジトリの表記は Apache-2.0（VAE 単体の元の表記は要確認） |
| wan | `Wan2.2-TI2V-5B-Q5_K_M.gguf` | `diffusion_models/`（または `unet/`） | [QuantStack/Wan2.2-TI2V-5B-GGUF](https://huggingface.co/QuantStack/Wan2.2-TI2V-5B-GGUF)（元：[Wan-AI/Wan2.2-TI2V-5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B)） | Apache-2.0 |
| wan | `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `text_encoders/` | [Comfy-Org/Wan_2.2_ComfyUI_Repackaged](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged)（`split_files/text_encoders/`。元：[google/umt5-xxl](https://huggingface.co/google/umt5-xxl)） | Apache-2.0 |
| wan | `wan2.2_vae.safetensors` | `vae/` | [Comfy-Org/Wan_2.2_ComfyUI_Repackaged](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged)（`split_files/vae/`） | Apache-2.0 |

ライセンスは 2026-12-27 に Hugging Face のモデルカードで見た表記です。使う前に必ず各ページで最新の条件を確かめてください。
ファイル名を変えて置いた時は `config.json` の `models` を直します。

### ComfyUI のカスタムノード

| ノード | 使うモード | 入手先 | ライセンス |
|---|---|---|---|
| ComfyUI-GGUF（`UnetLoaderGGUF`） | wan | [city96/ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) | Apache-2.0 |

ComfyUI-GGUF は `ComfyUI/custom_nodes/` に入れ、その `requirements.txt`（`gguf` パッケージ）を ComfyUI の Python に入れます。
ほかのノード（`EmptyFlux2LatentImage`・`Flux2Scheduler`・`ReferenceLatent`・`Wan22ImageToVideoLatent`・`CreateVideo`・`SaveVideo` など）は ComfyUI 本体のものです。
足りないノードやモデルは `python runner.py --check` で分かります（下を参照）。

## 準備

1. このフォルダを置く（例：ComfyUI の portable 版と同じ階層）。
2. `config.example.json` を `config.json` にコピーして直す。
   - `profiles.still` と `profiles.wan`：ComfyUI を起動する Python（`py`）・作業フォルダ（`cwd`）・引数（`args`）。相対パスはこのフォルダから数えます。`{root}` はこのフォルダに置き換わります。例は ComfyUI portable 版を `../ComfyUI_windows_portable` に置いた場合です。
   - 2 つは同じ ComfyUI でかまいません。絵と動画で ComfyUI を立て直してメモリを空けるため、分けて書けるようにしてあります。
   - モデルが ComfyUI の `models` 以外にある時は、`comfy/extra_model_paths.example.yaml` を `comfy/extra_model_paths.yaml` にコピーして直し、`model_paths` に書く。
   - `comfy_port`（既定 8391）は、このツールが自分で立てる ComfyUI のポートです。普段使いの ComfyUI（8188）とは別にしてください。
3. 確認（GPU を使わない。CPU で ComfyUI を立て、ノード名・入力名・モデル名がそろっているかを見る）：
   ```
   python -I runner.py --check
   ```
4. テスト（GPU も ComfyUI も使わない）：
   ```
   python -m unittest discover -s tests
   ```

## 使い方

`start.bat` をダブルクリック（または `python -I server.py --open`）→ ブラウザで http://127.0.0.1:8765/ が開きます。127.0.0.1 だけで待つので、この PC からだけ見えます。窓を閉じると終了します。

1. 上でモードを選ぶ（絵 Animagine／絵 klein／動画 Wan2.2）。
2. ボタンを押して組み立てる。「選んだもの」はドラッグで並べ替え、Animagine は ＋／− で強さを変える。
3. 「生成する」。klein は参照画像が任意、動画は最初のコマが必須（ギャラリーの「この絵を動画に」が早い）。

橙のバッジ「出にくい」は、その書き方では狙った結果が出にくいものです。

### 自分で書く
- 「肯定」「否定」の欄は直接書き換えられます。書き換えると「手で編集中」になり、その文がそのまま生成に使われます（Ctrl+Z で戻せます）。
- 手で編集中にボタンを押すと、カーソル位置（触っていなければ末尾）に語を足します。ボタンを外しても本文は消しません。
- 「ボタンの内容で作り直す」で、手書きを捨ててボタンの内容に戻します（確認あり）。
- 「自由に書く」には長い文をそのまま貼れます。Animagine のタグ列は「ボタン（チップ）に分ける」で並べ替えや強さの調整ができます。
- プリセット・履歴・「この設定をもう一度」は手で書いた文も残します。

### できたプロンプトをコピーする
「できたプロンプト」の上の 3 つのボタンで、生成に実際に使う文をそのままコピーできます（ほかの画像生成ツールに貼る時など）。

![コピーのボタン](docs/images/ui-copy.png)

- 「ポジティブをコピー」「ネガティブをコピー」：サーバーで組み立てた後の文（大人の指定と年齢の否定語を足した後）。ComfyUI に送る文と同じです。
- 「両方コピー」：次の形のふつうの文字列。動画（Wan）は設定の行もつきます。
  ```
  Positive: masterpiece, high score, ..., 1girl, solo, adult, mature female, ...
  Negative: lowres, bad anatomy, ..., child, loli, shota, young, ...
  Settings: 512x896, 49 frames, 20 steps, CFG 5, seed random
  ```
- ギャラリーの各作品の「プロンプトをコピー」は、その作品に使った文（保存した `.json` の中身）を同じ形でコピーします。
- コピーできると「コピーしました」と出ます。`navigator.clipboard` が使えないブラウザでは、隠した入力欄からのコピーに切り替えます。

### テンプレート
画面の状態（モード・選んだボタン・自由入力・否定・生成の設定）をテンプレートとして呼び出せます。組み込みで 166 種類あります。

![テンプレートの画面](docs/images/ui-templates.png)

| 種類 | 数 | 中身 |
|---|---|---|
| 人物の場面 | 77 | 仕事・季節・趣味・街・旅（上の例の 16 場面を含む：オフィス、バリスタ、着物と桜、山歩き、シェフ、ステージ、雪の街、雨と傘、アトリエ、ゲームの机、研究室、花屋、木工、川べり、温室、湖畔のキャンプ ほか） |
| 衣装 | 31 | オフィスカジュアル、仕事の制服（コンシェルジュ・カフェ・白衣）、和装、スポーツ、冬服、フォーマル など |
| 構図 | 15 | バストアップ、全身、横顔、見上げ、俯瞰、顔アップ、引き ほか |
| 光と時間 | 15 | 夕方、夜の街、雨、逆光、朝、木漏れ日、映画風 ほか |
| 画風 | 12 | アニメ塗り、水彩風、3DCG風（klein 向け）、厚塗り、90年代アニメ、絵本風 ほか |
| 動画 | 16 | Wan のしぐさとカメラ：うなずく、手を振る、振り向く、親指を立てる、ゆっくり寄る、ループ など |

人物はすべて架空の大人です。実在の人物・既存のキャラクター・ブランドは入っていません。

使い方：
1. 上のタブで種類を選ぶか、検索欄に語を入れる（日本語・英語・タグ名で探せます）。「今のモードで使えるものだけ」で絞れます。
2. テンプレートを押すと、差し込み口（例：服・表情・髪の色・カメラ）が出ます。ボタンの一覧から選ぶか「自由に書く…」で英語を書きます。「（入れない）」も選べます。
3. 「この内容で読み込む」。読み込んだ後も、ボタン・自由入力・否定・設定は全部ふつうに変えられます。

- 「人物の場面」は今の選択を**置き換え**ます。衣装・構図・光・画風・動画は今の選択に**重ね**ます（同じ種類のボタンだけ入れ替え、ほかはそのまま）。重ねられないモードの時は、テンプレートのモードに切り替えます。
- 「マイテンプレート」：名前を入れて「今の状態をテンプレートとして保存」。チェックしたカテゴリのボタンは差し込み口になり、読み込む時に選び直せます。名前の変更・削除もここでできます。保存先は `state/templates.json`（公開しないフォルダ）。
- 「書き出す（JSON）」「読み込む（JSON）」で、ほかの PC や人とテンプレートをやりとりできます。読み込む時は、形式（知らない項目は不可）・大きさ（256 KB まで）・下の「安全のための決まり」を確かめ、1 つでもだめなら全部断ります。
- 組み込みのテンプレートは `templates/builtin.json` にあります（`mode`・`category`・`title_ja`・`title_en`・`state`・`settings`・`slots`）。足した時は `python -m unittest discover -s tests` で確かめられます。

テンプレートは画面の状態を作るだけで、プロンプトは毎回ボタンと同じ組み立て（`prompt.py`）を通ります。テンプレートから安全の決まりを外すことはできません。

### 出力
`outputs/<日付>/` に画像／動画と、同じ名前の `.json`（プロンプト・否定・設定・seed・モデル）。プリセットと履歴は `state/`、ログは `state/logs/`。

### 単語を増やす（vocab.json）
`categories[].items[]` に足して、ページを再読み込みします。
```json
{ "label": "ボタンの名前", "tag": "animagine tags", "en": "sentence part for klein / wan", "badge": "任意", "note": "任意", "weak": false }
```
動画の `en` の `{p}` は her／his／their に置き換わります。足した語も下の「安全のための決まり」で調べます。

## GPU の順番待ち

ジョブは `state/queued/` に並び、`gpu_turn.py` が 1 回の番（最長約 20 分）ごとに ComfyUI を立てて作り、終わったら自分の ComfyUI だけを止めます。

始める条件（`config.json` の `gate` と `min_free_gib`）：VRAM の使用が 2500 MiB 未満（ほかのアプリが GPU を使っていない）、GPU が 85℃ 未満、空きコミットが足りる、出力先の空きが 8 GB 以上。
生成中も 85℃ か空きコミット 6 GiB 未満で止めます。14 時間待っても始められなければ失敗にします。3 回続けて 1 本も作れなければ止めます。
画面の「取り消す」「今の 1 本で終える」「GPU の状況を見る（読むだけ）」が使えます。

## 1 台の GPU を複数のツール・エージェントで分け合う

既定（`"gpu_lease": {"mode": "none"}`）では、ほかのツールとは譲り合いません。このツールの順番待ちだけを順に作ります。

同じ GPU を、別の生成ツールや学習・評価のスクリプト、AI エージェントなどと順番に使いたい時は `"mode": "file"` にします。
ファイル 2 つだけの決まりなので、ほかのツールも同じ決まりを守れば（言語を問わず）一緒に使えます。決まりの中身は `lease.py` の先頭に書いてあります。

- **順番表**（`queue_file`）：1 行に 1 者の名前（`name`）。先頭の者だけが GPU を使う。並ぶ時は末尾に足す（割り込まない）。番が終わったら自分の行を消し、残りがあれば末尾に並び直す。
- **旗**（`flag_file`）：GPU を使っている間だけ置く。排他的に作る（既にあれば作れない）。中身は `owner=<名前> phase=gen created=<時刻> pid=<pid> (...)`。消すのは持ち主だけ。持ち主のプロセスが落ちて残った自分の旗は次の起動時に片づける。
- **横の旗**（`flag_file` + `.sidecar`）：旗の持ち主が GPU を使わない作業（旗に `phase=score` か `gpu=none`）で、VRAM もほぼ空いている時に限り、順番が次の者は旗の横で 1 回分だけ動いてよい（`sidecar_next_to_cpu_only`）。
- 先頭なのに自分の都合（旗以外）で 10 分始められない時は、後ろを止めないように末尾へ下がる。

`queue_file` と `flag_file` は、分け合う全員が読み書きできる同じ場所を指してください（相対パスはこのフォルダから数えます）。

順番表に書く名前は `gpu_lease.name` か、起動時の `--queue-name` で決めます（`--queue-name` が優先）。
サーバーは `gpu_turn.py` をいつも `--queue-name <名前>` つきで起動するので、プロセスのコマンドラインを見れば、順番表のどの行がどのプロセスかが分かります。

```
python -I server.py --queue-name my-pb
```

## 安全のための決まり（外せません）

この決まりは機能の一部で、既定で有効、設定では外せません（`prompt.py` に書いてあります）。

- 人物は大人だけ。肯定文に `adult`（klein・Wan は「Every person shown is an adult.」などの一文）が必ず入ります。
- 子ども・若く見える人物を避ける否定語（`child, loli, shota, young, …, underage, aged down`）が否定文に必ず入ります。大人の指定を打ち消す語（`adult`・`mature` など）は否定文から外します。
- 子ども・学生服・20 歳未満の年齢・露骨な性の言葉は、ボタン・自由入力・貼り付け・`vocab.json` のどこから来ても拒否し、理由を出して生成しません。
- サーバーが足した語・外した語は画面に出ます。
- テンプレート（組み込み・自分で保存したもの・読み込んだもの）も同じ組み立てと確認を通ります。使えない言葉が入ったテンプレートは保存も読み込みもできません。
- 「露出を避ける」否定（`nsfw, nude, underwear`）は定型のボタンで、外せます。
- 実在の人物の写真や、大人でない人物の画像を参照画像・最初のコマに使わないでください。

## 制限
- NVIDIA の GPU と `nvidia-smi` が前提です。VRAM・温度が読めない時は始めません（`gate.max_vram_used_mib` を `null` にすると VRAM の確認だけ外せます）。
- 解像度は 8 GB に収まる範囲に制限しています（静止画は 1024×1536 相当まで、動画は 896×640 相当まで・49／73 コマ）。
- klein は否定文を使わないモデルです（記録には残ります）。
- 画面は日本語だけです。
- 確認は Windows 11 だけです。Linux でも動くように書いてありますが未確認です。
- 生成の速さ・品質はモデルと GPU 次第です。

## ライセンス

MIT License（[LICENSE](LICENSE)）。
モデルの重みとカスタムノードはこのリポジトリに含まれず、それぞれのライセンスに従います。

---

<a id="english"></a>
## English

### What it is
A local web UI for building image/video prompts with buttons plus free text, and generating them on the spot with ComfyUI. Tuned for **8 GB VRAM** GPUs. Three modes:
- **anima** — Animagine XL 4.0 (Danbooru-style tags, per-tag weights)
- **klein** — FLUX.2 klein 4B (sentences, optional reference image for "same person, new scene")
- **wan** — Wan2.2 TI2V-5B GGUF Q5_K_M (image to a 2–3 s video, optional ping-pong loop)

The UI text is Japanese only.

### Screenshots and examples
See [スクリーンショット](#スクリーンショット) and [例 / Examples](#例--examples) above: the Animagine and klein screens with the prompt being built, the gallery, the template panel, and a 4×4 grid of images generated with this tool (mode and model listed per image).

### Requirements
- NVIDIA GPU with 8 GB+ VRAM and `nvidia-smi`
- 14–20 GiB free commit memory (RAM + page file)
- Python 3.10+ (the UI server uses the standard library only; tested on 3.12)
- A recent ComfyUI with FLUX.2 and Wan2.2 support, plus [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) (Apache-2.0) and its `gguf` requirement
- Optional: ffmpeg (ping-pong videos)
- No Node.js. Tested on Windows 11 only.

Model weights are **not** included. Download them from the official pages listed in the Japanese table above (file name, target folder under `ComfyUI/models/`, source, license as shown on the model card on 2026-12-27): Animagine XL 4.0 is CreativeML Open RAIL++-M; FLUX.2 klein 4B (fp8), Qwen3-4B text encoder, Wan2.2 TI2V-5B (GGUF), UMT5-XXL and the Wan2.2 VAE are Apache-2.0; the FLUX.2 VAE is listed as Apache-2.0 in the Comfy-Org repo (original VAE license to be confirmed). Always check the current terms yourself.

### Setup
1. Copy `config.example.json` to `config.json` and edit `profiles.still` / `profiles.wan` (ComfyUI's Python, working folder and arguments; relative paths are resolved from this folder, `{root}` is replaced with it). Both profiles may point to the same ComfyUI.
2. If your models live outside ComfyUI's `models` folder, copy `comfy/extra_model_paths.example.yaml` to `comfy/extra_model_paths.yaml` and set `model_paths`.
3. `python -I runner.py --check` starts ComfyUI on the CPU and checks node names, inputs and model names (no GPU).
4. `python -m unittest discover -s tests` runs the tests (no GPU, no ComfyUI).

### Usage
Run `start.bat` (or `python -I server.py --open`) and open http://127.0.0.1:8765/ (localhost only). Pick a mode, click buttons or type, then "生成する" (generate). Outputs go to `outputs/<date>/` with a JSON sidecar (prompt, negative, settings, seed, model). Add words in `vocab.json`.

### Copy as text
Three buttons above the built prompt copy exactly the text that is sent to ComfyUI (after the server-side build, including the enforced adult wording and age negatives): **ポジティブをコピー** (positive), **ネガティブをコピー** (negative) and **両方コピー** (both), which gives plain text:
```
Positive: ...
Negative: ...
Settings: 512x896, 49 frames, 20 steps, CFG 5, seed random   (Wan only)
```
Each gallery item has **プロンプトをコピー**, which copies the prompt saved with that image or video in the same format. A small "コピーしました" toast confirms the copy; if `navigator.clipboard` is unavailable, a hidden textarea with `execCommand('copy')` is used. See the [screenshot](docs/images/ui-copy.png).

### Templates
A template is a saved UI state: mode, chosen buttons, free text, negatives and settings, optionally with named slots (e.g. outfit, expression, hair color, camera) that you fill from a dropdown of vocabulary buttons or free text when applying it.

![Template panel](docs/images/ui-templates.png)

- **166 built-in templates** in `templates/builtin.json` (each has `mode`, `category`, `title_ja`, `title_en`): scenes 77 (work, seasons and events, hobbies, town, travel — including the 16 example scenes above), outfits 31, composition 15, light and time 15, art style 12 (including a 3D CG look for klein), video 16 (Wan gestures and camera moves: nod, wave, look back, hair tuck, sip, slow push-in, pan, loop…). All people are fictional adults; no real people, existing characters or brands.
- Category tabs, search (Japanese, English or tag names) and a "usable in the current mode" filter. Click a template, pick the slot values, then **この内容で読み込む** (apply). Everything stays editable afterwards.
- Scene templates replace the current selection; outfit, composition, light, style and video templates are layered on top (only buttons of the same category are swapped). If a template cannot be layered onto the current mode, the app switches to the template's mode.
- **My templates**: **今の状態をテンプレートとして保存** saves the current state (checked categories become slots); rename and delete are available. They are stored in `state/templates.json` (gitignored).
- Export / import as JSON. Imports are checked for format (unknown fields are rejected), size (256 KB max) and the safety rules below; if any template fails, nothing is imported.
- Templates only produce UI state; every prompt still goes through the same build in `prompt.py`, so a template can never bypass the safety rules.

### Sharing one GPU between several tools / agents
By default (`"gpu_lease": {"mode": "none"}`) the app only runs its own local queue, after checking VRAM use, temperature, free memory and disk space.
Set `"mode": "file"` to share one GPU with other tools, scripts or agents through two plain files (any language can follow the protocol; see the top of `lease.py`):
- **queue file**: one name per line; only the first line may use the GPU; join at the end, never cut in.
- **flag file**: present only while the GPU is in use, created exclusively, `owner=<name> phase=gen created=… pid=…`; only the owner removes it.
- **sidecar flag** (`<flag>.sidecar`): if the flag holder is doing CPU-only work (`phase=score` or `gpu=none`) and VRAM is nearly free, the next in line may run one turn next to it.
- If you are first but cannot start for your own reasons for 10 minutes, you move to the end of the queue.

The name written to the queue is `gpu_lease.name`, or `--queue-name <name>` on the command line (which wins), e.g. `python -I server.py --queue-name my-pb`. The server always starts `gpu_turn.py` with `--queue-name`, so the process command line shows which queue line belongs to which process.

### Safety (always on)
These rules are a feature: on by default, in the code (`prompt.py`), and **not** removable by configuration.
- Adults only: `adult` (or "Every person shown is an adult." for klein/Wan) is always added to the positive prompt.
- Age negatives (`child, loli, shota, young, …, underage, aged down`) are always added; words that would negate "adult" are removed from the negative prompt.
- Words about children, school uniforms, ages under 20, and explicit sexual content are rejected from every source (buttons, free text, pasted text, `vocab.json`); the server explains why and does not generate.
- Everything the server added or removed is shown in the UI.
- Templates (built-in, saved or imported) go through the same build and checks; a template with blocked words cannot be saved or imported.
- Do not use photos of real people or images of minors as reference images or first frames.

### Limitations
NVIDIA only; resolutions capped to fit 8 GB; klein ignores negative prompts; Japanese UI; tested on Windows 11 only.

### License
MIT License (see [LICENSE](LICENSE)). Model weights and custom nodes are not included and keep their own licenses.
