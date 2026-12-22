# 架構與 API 契約

所有路徑前綴 `/api`；`P` = `/api/projects/{slug}`。錯誤一律 `HTTPException(status, "繁體中文說明")`。
UI 與訊息全為台灣繁體中文。

## 後端慣例
- 路由檔 `backend/app/routers/<模組>.py` 內定義 `router = APIRouter(prefix="/api/projects/{slug}", tags=[...])`，`main.py` 會自動載入 `routers/` 內所有模組的 `router`。
- 取得連線：`from ..deps import Con` → `def f(con: Con)`；專案目錄：`from ..deps import Root`。`Con` 在請求成功時 commit、例外時 rollback。
- 一般 `def`（非 async），由 FastAPI 執行緒池執行。上傳用 `UploadFile`，`file.file.read()`。
- 共用工具：`db.row_to_dict / all_dicts / dumps / update_row`；`core.apa`（引用格式）、`core.grounding.check`（防幻覺）、`core.llm.get_provider() / provider_for_sensitive() / parse_json`。
- Schema 全在 `app/db.py`，模組不得自行建表。
- 任何 AI 功能都要有離線規則版（`provider.is_ai == False` 時走規則）。離線結果必須由專案真實資料推得，**禁止假資料、禁止編造文獻或統計值**。
- 內文引用 token：`[@S12]`、`[@S12:p.5]`、多筆 `[@S1;@S2]`、敘述式 `[@S12|n]`（S 後為 sources.id）。

## 統一分析結果格式（analyses.result）
```jsonc
{
  "tables": [{"title":"描述統計摘要表","columns":[{"key":"var","label":"變項","align":"left"},{"key":"m","label":"M","italic":true}],
              "rows":[{"var":"自我效能","m":"3.52"}], "note":"註文字串，可空"}],
  "figures": [ // 前端用 Recharts 畫，type 只有以下幾種
    {"type":"bar","title":"","x":"name","series":["mean"],"data":[{"name":"前測","mean":3.1}]},
    {"type":"histogram","title":"","data":[{"bin":"1.0–1.5","count":4}]},
    {"type":"scatter","title":"","xLabel":"","yLabel":"","data":[{"x":1,"y":2}],"line":[{"x":1,"y":1.8},{"x":5,"y":4.2}]},
    {"type":"line","title":"","x":"n","series":["power"],"data":[{"n":10,"power":0.2}]},
    {"type":"heatmap","title":"","labels":["A","B"],"matrix":[[1,0.3],[0.3,1]]},
    {"type":"path","title":"","nodes":[{"id":"X","label":"X"}],"edges":[{"from":"X","to":"M","label":".42***"}]},
    {"type":"dendrogram","title":"","leaves":["A區"],"max":9.1,"cut":3.2,"links":[[[0,0],[1,0],[1,1],[0,1]]]}
  ],
  "checks": [{"name":"常態性（自我效能）","status":"pass|warn|fail","detail":"W = 0.98, p = .21","suggestion":"","alternative":{"kind":"wilcoxon","label":"改用 Wilcoxon","params":{}}|null}],
  "text": "APA 7 中文敘述，可直接貼進第四章，統計符號以 *斜體* 標記",
  "stats": { "機器可讀數值，未四捨五入": 0 }
}
```
表格儲存格一律為已格式化字串：p 與相關不寫前導零（.032、< .001），其餘兩位小數。

## 模組 3（量化）＋模組 8　`routers/quant.py`、`app/stats/`
| 方法 路徑 | 說明 |
|---|---|
| GET `/api/analysis-kinds`（不分專案，另開 `global_router`） | `[{kind,label,group,description,needs_dataset,params:[{name,label,type:"column|columns|columns_group|number|select|text|boolean",required,default,options:[{value,label}],help,numeric_only}]}]`；`columns_group`＝`{構面名:[欄位]}` |
| GET P/datasets | `[{id,name,file_name,n_rows,columns:[{name,dtype:"numeric|text|datetime",missing,unique,min,max,label}],transforms,created_at}]` |
| POST P/datasets (multipart file, name?) | csv(utf-8/utf-8-sig/cp950)/xlsx/xls/sav → dataset |
| GET P/datasets/{id}/preview?limit=50 | `{columns:[...],rows:[{}],total}`（已套用 transforms） |
| POST P/datasets/{id}/transforms | `{type:"reverse",columns,min,max}`｜`{type:"mean|sum",name,columns,min_valid}`｜`{type:"difference",name,minuend,subtrahend}`｜`{type:"center",name,column}` → dataset。reverse 產生 `<欄>_r` 新欄，不覆寫 |
| DELETE P/datasets/{id}/transforms/{index} · DELETE P/datasets/{id} | |
| GET P/analyses?kind= · GET/DELETE P/analyses/{id} | `{id,dataset_id,kind,title,params,result,created_at,plain:{answer,points,next}|null}`；plain 為讀取時產生的白話解讀（stats/plain.py，固定句型） |
| POST P/analyses | `{dataset_id,kind,title?,params}` → 執行並存檔；參數錯誤 400 且訊息說明怎麼修 |

kinds：`descriptives` `frequencies` `reliability`(α、ω、題總相關、刪題後 α) `efa`(KMO、Bartlett、因素負荷) `correlation`(pearson/spearman/kendall) `regression`(多元，含 VIF、殘差檢定) `hierarchical_regression` `paired_t`(差異分數、dz、CI；自動附常態檢查) `wilcoxon` `independent_t`(Levene、自動 Welch) `mannwhitney` `anova`(含事後比較、Welch) `ancova`(斜率同質性、調整後平均數、Bonferroni) `kruskal` `chi_square` `assumptions`(常態、同質、VIF 體檢) `power`(G*Power 式：t 獨立/配對、ANOVA、相關、多元迴歸；a priori／post hoc／敏感度) `cfa`(semopy；CFI/TLI/RMSEA/SRMR、CR、AVE) `mediation`(bootstrap CI、固定 seed) `moderation`(中心化、簡單斜率) `multilevel`(隨機截距、ICC) `sem`(潛在變項路徑、直接／間接／總效果、蒙地卡羅 CI) `cluster`(Ward／K 平均、輪廓係數、樹狀圖)。
`stats/design.py`：`rm_anova` `friedman` `two_way_anova` `mixed_anova` `group_differences` `manova` `logistic`；`stats/survey.py`：`item_analysis` `one_sample_t` `partial_correlation` `multiple_response` `goodness_of_fit` `rater_agreement` `common_method` `data_check`。
轉換另有 `recode {column,name,rules}`、`standardize {column,name}`、`exclude {column|"__row__",op,value}`（保留原始列索引，「第 N 筆」永遠指原始資料）。

## 模組 3（質性）　`routers/qual.py`
- POST P/deidentify/preview `{text, custom_terms?:[{term,replacement}]}` → `{masked, hits:[{start,end,text,type:"姓名|電話|手機|電子郵件|身分證|地址|學校機構|日期|自訂",replacement}], notice}`。**不存任何東西**。start/end 對應輸入原文。
- GET/POST P/transcripts `{title,participant,text,attributes:{},deid_confirmed}`；`deid_confirmed` 必須為 true，否則 400（只存遮罩後文本）。GET 列表不含 text 而含 `length,coding_count`；GET P/transcripts/{id} 含 `text,codings:[{id,code_id,start,end,quote,memo,code_name,color}]`；DELETE。
- GET P/codes → 扁平 `[{id,parent_id,name,level,description,color,count}]`（count＝直接編碼次數）；POST；PATCH /{id}（禁止循環 parent，400）；DELETE /{id}；POST P/codes/{id}/merge `{into_id}`。
- POST P/codings `{transcript_id,code_id,start,end,memo}`（quote 由後端從 text 切出）；PATCH /{id} `{memo,code_id}`；DELETE。
- GET P/quotes?code_id=&include_children=true → `[{id,quote,transcript_id,title,participant,code_id,code_name,memo}]`
- GET P/code-matrix → `{codes:[{id,name}],transcripts:[{id,title,participant}],matrix:[[n]]}`
- POST P/transcripts/{id}/suggest-codes → `{provider,suggestions:[{name,start,end,quote,reason}]}`；用 `provider_for_sensitive()`；AI 的 quote 必須逐字存在於原文，否則丟棄。離線：以 jieba 關鍵詞＋重複出現語句給候選。

- 逐字稿 `attributes`：固定鍵 `kind,date,place,minutes`，其餘是受訪者背景；PATCH P/transcripts/{id} `{title,participant,attributes}`；POST P/transcripts/read-file 讀 .docx 回傳文字，不儲存。
- 編碼另有 `include,exclude,role`，存在 `code_notes`。引述附 `ref`：`資料類型-代號-日期-第幾段`。
- `routers/qualwork.py`：P/qual/{overview,agreement,saturation,cooccurrence,search?q=}、GET P/qual/tables/{kind}、POST P/qual/tables `{kind}`（存成 `analyses.kind=qual_*`，重存會更新，寫作頁可直接插入）、GET P/qual/export/{kind}、POST P/codings/bulk、P/second-codings、P/memos。
- 第二位編碼者存在 `second_codings`，刻意與 `codings` 分開，不影響任何既有統計。
- `services/qualwork.py` 不可匯入 `app.stats`：網頁版的統計套件是用到才載入。
- 後來才加的表列在 `db.ADDED`：舊專案開啟時補建；空表不計入雲端同步比對。

## 研究文件　`routers/research_docs.py`
- GET P/research-docs、PUT P/research-docs/info、GET P/research-docs/{kind}（docx）。基本資料存在 `meta.research_info`。

## 模組 5　`routers/instruments.py`
- GET P/instruments、GET P/instruments/{id} → `{id,name,kind,spec,items:[{id,position,dimension,text,reversed,probes}]}`；POST `{name,kind,spec,items?}`；PATCH `{name,spec}`；DELETE。
- POST P/instruments/{id}/items、PATCH/DELETE P/instrument-items/{id}；POST P/instruments/{id}/reorder `{ids}`。
- POST P/instruments/{id}/generate `{per_dimension:5, reversed_per_dimension:1}` → `{provider, items:[{dimension,text,reversed,probes}]}`，只是草稿不存檔，前端勾選後再 POST items。離線：由操作型定義拆出行為／感受／信念／頻率語句套句型；訪談版產出開場、核心、追問、結尾。
- POST P/instruments/{id}/cvi/ratings `{expert, ratings:[{item_id,score,comment}]}`；DELETE P/instruments/{id}/cvi/experts/{expert}；
  GET P/instruments/{id}/cvi → `{experts,items:[{item_id,position,text,dimension,scores:{expert:score},i_cvi,kappa,decision:"保留|修改|刪除"}],s_cvi_ave,s_cvi_ua,n_experts,threshold,note}`。I-CVI=評 3、4 比例；門檻：≤5 位專家 1.00，≥6 位 .78；修正 kappa*=(I-CVI−Pc)/(1−Pc)。
- GET P/instruments/{id}/export?kind=survey|cvi_form|interview → docx 檔。

## 模組 6　`routers/gaps.py`
- GET P/gaps → `{coverage:{total,with_method,with_population,with_variables,with_direction}, matrix:{rows:[變項],cols:[對象],cells:[[{count,source_ids}]]}, methods:[{method,count,source_ids}], pairs:[{iv,dv,positive:[ids],negative:[ids],null:[ids],mixed:[ids],conflict:bool}], gaps:[{type:"對象|方法|變項組合|年代|結論衝突",title,detail,source_ids,strength:"強|中|弱"}], notice}`。資料欄位不足時 notice 要說明「缺口僅反映庫內文獻」。
- GET P/arguments → 論點圖譜 `{nodes:[{id,type:"claim|source",label,source_id?}],edges:[{from,to,relation:"support|oppose|null|mixed"}]}`。

## 模組 7　`routers/reviews.py`
- GET P/personas；GET P/reviews?section_id=&status=；PATCH P/reviews/{id} `{status}`；DELETE P/reviews/{id}
- POST P/reviews/run `{section_id, personas:[...]}` → `{provider,reviews:[...]}`：清除該節同 persona 且 open 的舊批註再新增。review＝`{id,persona,section_id,block_id,severity,comment,suggestion,origin,status}`。規則版要檢查真實內容（例如：第三章未交代樣本數依據／信效度、因果用語配相關設計、段落無引用、名詞未定義、手打引用不在庫、p = .000、實務意涵缺漏），AI 版加在規則版之後。
- POST P/reviews/{id}/apply → 用 `services.writing.propose(con, root, section_id, block_id, instruction)` 建 revision，回傳 revision（鎖定段落 409）。

## 模組 9　`routers/mixed.py`
- GET/POST P/joint-rows、PATCH/DELETE P/joint-rows/{id} `{theme,analysis_id,quant_finding,code_id,qual_finding,relation,meta_inference}`，GET 附 `analysis_title,code_name,quotes:[最多3則]`。
- POST P/joint-rows/auto → 以分析（title、變項名）與編碼名稱／描述／引述的文字重疊，替每個編碼配一個最相關的推論性分析，產生草稿（relation 一律 undecided，由研究者判斷），已存在的配對不重複；回傳 `{created:[...],unmatched_analyses:[...],unmatched_codes:[...]}`。
- GET/POST P/deviant-cases、PATCH/DELETE P/deviant-cases/{id}；GET P/deviant-cases/candidates → `{quant:[{dataset_id,row,label,detail}],qual:[{transcript_id,title,detail}],joint:[{joint_row_id,theme,detail}]}`（量化：迴歸類分析以標準化殘差 |z|>2.5 重算；質性：僅單一受訪者出現的編碼）。

## 模組 10　`routers/graph.py`
- GET P/graph → `{nodes:[{id:"s1|c3|v自我效能",type:"source|section|variable",label,detail,cite_count,flags:["orphan"|"overused"|"uncited"|"no_text"]}],links:[{source,target,type:"cites|studies",weight}],issues:[{type,label,detail,node_ids}]}`。孤島章節＝有內容但 0 引用（第四章及「研究目的」「研究問題」類節不算）；過度引用＝單一文獻佔全文引用 >25% 且 ≥5 次。

## 模組 11　`routers/versions.py`（Git 在 core/gitsvc.py）與 `routers/health.py`
- GET P/versions；POST P/versions `{message}`；GET P/versions/diff?a=&b=（b 省略＝目前稿）→ `[{file,before,after}]`；POST P/versions/restore `{ref}`；POST P/branches `{name}`；POST P/branches/switch `{name}`
- GET P/health → `{score,score_parts:[{name,score,max,detail}],chapters:[{id,number,title,chars,target,ratio,paragraphs,cited_paragraphs,citation_coverage,citations}],ai_tone:{total,per_thousand,hits:[{phrase,category,count,suggestion,places:[{section_id,block_id,excerpt}]}]},long_sentences:[{section_id,block_id,length,excerpt}],totals:{chars,citations,sources_used,sources_total}}`

## 模組 1／2／4（核心）
見 `routers/library.py`、`routers/writing.py`、`routers/exporting.py`；互動文件：啟動後開 `/docs`。
