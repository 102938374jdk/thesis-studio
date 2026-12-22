# thesis-studio　論文工作台

離線優先、多專案的學術研究與論文工作台。資料全部留在這台電腦；不設定 AI 也能使用。

## 啟動

需要 Windows、Python 3.12+、Node.js 22+、Git。

```
雙擊 start.bat
```

第一次會建立虛擬環境、安裝套件（後端約 500 MB）並建置前端，之後直接開啟 <http://127.0.0.1:8321>。關閉視窗即停止。

| 用途 | 指令 |
|---|---|
| 開發模式（前後端熱更新，網址 5173） | `.\start.ps1 -Dev` |
| 換連接埠／不開瀏覽器 | `.\start.ps1 -Port 9000 -NoBrowser` |
| API 文件 | 啟動後開 `/docs` |

想先看完整流程：首頁按「建立範例專案」。

## 線上版

網址：https://102938374jdk.github.io/thesis-studio/ 。打開就能用，不必安裝；整套 Python 後端直接在瀏覽器裡執行，沒有伺服器。

- 不登入：資料只存在這個瀏覽器，清除瀏覽資料就會消失。
- 登入（email 或 Google）：論文先在瀏覽器加密（AES-GCM），再同步到 Firestore。備援碼請收好，密碼和備援碼都遺失就救不回來。
- 同步範圍：文獻、草稿、資料集、逐字稿、版本紀錄。PDF 原檔與匯出檔不上雲端；單一專案上限約 36 MB。
- 兩台裝置都改過同一個專案時，兩份都會保留。
- 和本機版的差別：沒有 AI 改寫、不能匯入 SPSS `.sav`、不能用 Pandoc 匯出；版本紀錄只用於網頁版。兩邊用「匯出 zip／匯入 zip」搬專案。
- 一次只能開一個分頁。

建置：`scripts/build_web.py` 打包後端 → `node scripts/build_pyc.mjs` 預先編譯 → `npm --prefix frontend run build:web`。推送到 main 會自動測試並部署。雲端權限規則在 `firebase/firestore.rules`，修改後要在 `firebase/` 執行 `firebase deploy --only firestore:rules --project thesis-studio-tw`。

## 本機版的登入密碼

預設不用登入，可在「設定 → 登入密碼」啟用。忘記密碼就刪除 `config/auth.json` 重設，專案不受影響。

## 測試與驗證

```
cd backend
.venv\Scripts\python.exe -m pytest -q          # 後端單元與整合測試
cd ..\frontend
npm test                                        # 編輯器轉換測試
npm run typecheck
cd ..
backend\.venv\Scripts\python.exe scripts\verify.py   # 真的啟動伺服器，跑過 11 個模組
```

測試與驗證都使用暫存資料夾，不會動到 `workspaces/`。

## 目錄

```
backend/app/
  db.py            核心 Schema
  main.py          應用程式；自動載入 routers/
  core/            專案、APA、防幻覺、LLMProvider、Git、向量檢索
  stats/           統計引擎（純函式）
  services/        各模組邏輯
  routers/         API
frontend/src/      pages/ 每模組一頁；components/ui 為 shadcn 風格元件
samples/           模擬問卷、去識別化逐字稿、範例文獻
workspaces/<slug>/ project.sqlite、sources/、datasets/、drafts/、exports/、.git
docs/ARCHITECTURE.md   API 契約
```

## 模組對照

| # | 模組 | 頁面 |
|---|---|---|
| 0 | 13 種研究類型的章節安排與步驟引導 | 首頁、研究步驟 |
| 1 | 多專案與文獻庫（PDF、TXT、BibTeX、RIS） | 首頁、文獻庫 |
| 2 | 填槽寫作、段落鎖定、Diff 採納 | 寫作 |
| 3 | 量化與質性分析（三級編碼、編碼簿、第二位編碼者一致性、飽和、研究手札、可信度檢查） | 量化分析、質性分析 |
| 4 | 引用雙向比對、docx 與三線表匯出 | 引用檢查與匯出 |
| 5 | 量表、CVI、訪談大綱、同意書與紀錄表範本 | 研究工具與表格 |
| 6 | 文獻缺口、論點圖譜 | 缺口雷達 |
| 7 | 四種口試委員 | 口試模擬 |
| 8 | 樣本數估算、資料健檢、項目分析、二因子／重複量數／混合設計、背景差異總表、邏輯斯迴歸、評分者一致性、前提檢查、CFA、結構方程、中介、調節、多層次、集群、多因子實驗、曲線擬合、ROC、存活、統合分析、單一受試、德爾菲、AHP 等共 53 種 | 量化分析 |
| 9 | 聯合展示表、矛盾案例 | 混合方法 |
| 10 | 文獻與章節圖譜 | 知識圖譜 |
| 11 | 快照、分支、Diff、健康度、AI 腔調偵測 | 版本、進度與健康度 |

## AI 設定（可省略）

預設是「離線樣板」：只重組你填的內容與文獻庫已登錄的發現，不呼叫模型。要啟用 AI，到「設定」選來源：

| 來源 | 需要補齊 |
|---|---|
| 本機 CLI（Claude Code、Codex、Gemini） | CLI 已安裝並登入 |
| Anthropic API | 環境變數 `ANTHROPIC_API_KEY` |
| OpenAI 相容端點 | 端點與模型名稱；雲端端點另需 `OPENAI_API_KEY` |
| Ollama | 本機服務已啟動，填入模型名稱 |

選用環境變數：`THESIS_EMBED_MODEL`（Ollama 嵌入模型名稱，設定後到「設定」重建索引）、`THESIS_STUDIO_HOME`（改變資料根目錄）、`THESIS_ALLOWED_HOSTS`（額外允許的網域，逗號分隔；設定後強制登入；對外請務必走 HTTPS）。金鑰只從環境變數讀取，不寫入檔案。

設定方式（PowerShell，重開視窗後生效）：`setx ANTHROPIC_API_KEY "你的金鑰"`

### 防文獻幻覺

- 內文引用存成 `[@S12]`，指向文獻庫；作者、年份與格式由程式產生，模型不能自己寫。
- 模型只看得到本節指定的文獻（未指定則為整個文獻庫）。
- 提案出現庫外來源、超出指定範圍或手打的不明引用時，不能採納。
- 提案中不在提供資料裡的數字會列出來請你核對。
- 這些檢查能擋「不存在的文獻」，擋不了「文獻存在但被錯誤轉述」，採納前仍須對照原文。

## 資料安全

- 伺服器只接受本機連線，並拒絕其他網站發出的寫入請求。
- 逐字稿只存遮罩後的版本，匯入前須確認已逐字檢查。預設不送往外部 AI；但已寫進草稿的受訪者原話，會隨草稿送給你選用的外部 AI。
- Git 只記錄 `drafts/`。PDF、資料集、逐字稿不進版本歷史，因此不會被快照備份；請用專案匯出 zip 備份。
- 專案匯出的 zip 含所有原始資料，分享前請留意個資。
- 刪除專案是移到 `workspaces/.trash`。

## 尚未實作與限制

- 沒有 OCR：掃描版 PDF 抽不到文字，需先自行 OCR。
- PDF 的作者欄不自動猜，需手動補；題名、年份、變項、結論方向是規則推測，會標「待核對」。
- 內建向量檢索是字面相似（字元 n-gram），不是語意模型；要語意檢索請設定 Ollama 嵌入模型。
- 離線模式只能清理用語與組合樣板，依指令改寫需要 AI。
- ODT、LaTeX、HTML 匯出需要 Pandoc：`winget install JohnMacFarlane.Pandoc`。
- Word 目次需在 Word 按 F9 更新。各校封面與頁碼規定不同，匯出後請對照系所規範。
- APA 格式涵蓋期刊、專書、專書章節、學位論文、研討會、網頁；法規、測驗、影音等類型以「其他」處理。
- 還原版本只還原正文與章節設定，不還原文獻庫、資料與分析結果。
- EFA 為最大概似法；CFA 為連續變項最大概似估計，沒有 WLSMV 與修正指標。多層次分析只有隨機截距；中介與調節各限一個變項。
- 結構方程模式只支援單向路徑、連續指標的最大概似估計；沒有多群組比較、修正指標與 PLS。
- 質性一致性以句子為單位、限兩位編碼者；第二位在同一個網站標記，資料另存，不計入主要統計。逐字稿匯入後不能改字，錄音不能自動轉文字。
- 重複量數的 Mauchly 與 MANOVA 的 Box's M 用卡方近似；混合設計的單純主要效果用各層自己的誤差項，數值可能和 SPSS 略有不同。
- 同意書等文件是通用範本，學校或倫理審查另有格式時以其為準。
- 相關分析的樣本數估算用 Fisher z 近似，可能與 G*Power 差 1 人。
- 單人使用，沒有帳號與同步。

`samples/references_zh_fictional.ris` 是虛構文獻，只供測試。`references_en.bib` 的書目已於 2026-12-22 以 DOI 核對。
