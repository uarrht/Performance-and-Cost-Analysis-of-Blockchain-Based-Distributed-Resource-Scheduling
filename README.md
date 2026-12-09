# Performance and Cost Analysis of Blockchain-Based Distributed Resource Scheduling

[研究提案](PROPOSAL.md) · [完整報告與逐輪結果](REPORT.md) · [程式碼](src/) · [實驗資料](data/)

**核心問題**　跨校共享運算資源時，如果每次預留都要經過多方驗證，一批工作要多等多久？這些等待能解決哪些爭議？

本研究有三項貢獻。

1. **建立可比較的原型。** 對相同工作序列套用相同分配規則，分別記錄中央式與鏈上流程的完成時間。
2. **區分兩種擴展。** 增加 Worker 會增加可分配容量。增加驗證者會改變共同簽署門檻。兩種調整分開計算效能與成本。
3. **提出採用條件。** 依照爭議發生的時間，區分事後對帳、派工前共同驗證，以及必須立即派工的情境。

## 主要結果

2 個 Worker、三個 seeds 的平均值如下：

| 指標 | 中央式 | Besu QBFT | 相對差異 |
|---|---:|---:|---:|
| 平均總耗時 | 13.75 秒 | 110.12 秒 | Besu 約 8.01 倍 |
| 平均吞吐量 | 3.720 jobs/秒 | 0.457 jobs/秒 | Besu 約低 87.7% |
| 平均 P95 完成延遲 | 10.60 秒 | 97.91 秒 | Besu 約 9.24 倍 |
| 平均排隊時間 | 3.30 秒 | 36.17 秒 | Besu 約 10.98 倍 |
| 平均交易納入區塊時間 | — | 6.00 秒 | 約一個 5 秒區塊週期 |

三個 seed 的每輪鏈上工作均完成。鏈上總耗時範圍為 97.42–116.66 秒，P95 完成延遲範圍為 85.06–104.40 秒。方向在三次試驗中一致，表示差異並非只由單一 seed 造成。不過三次重複仍屬初步樣本。

### 如何核對結果

先在 Worker 彙整表選取相同 Worker 數。每輪完成率為完成件數除以該輪經過秒數，再對三輪取算術平均。以未四捨五入的平均值計算，4 Workers 時中央式完成率為 Besu 的 **9.16 倍**。不能直接以 50 除以平均耗時重建平均完成率。

主比較和其他表格共用部分基準輪次，合計樣本時須去重。核對驗證者差異時，按相同 seed 配對，再對三組差值取平均。公開彙整表可檢查主要數字，完整部署另需網路設定、合約部署步驟與執行環境。

- [load-intensity-50jobs-summary.csv](data/load-intensity-50jobs-summary.csv)
- [summary-50jobs-3seeds.csv](data/summary-50jobs-3seeds.csv)
- [validator-count-50jobs-summary.csv](data/validator-count-50jobs-summary.csv)
- [worker-count-50jobs-3seeds-summary.csv](data/worker-count-50jobs-3seeds-summary.csv)
