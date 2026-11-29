# Performance and Cost Analysis of Blockchain-Based Distributed Resource Scheduling
### An Experimental Study of Scheduling Latency, Throughput, and Resource Consumption

## 組員
- B14902014 張祐瑋

## Slide 和 Report 連結
- Slide：本次交付的 10 頁期末簡報（隨本提案與報告一同提供於本對話）
- Report：[完整實驗數據、分析與圖表](results/experimental-results-analysis.md)

## 授權
- 本提案與報告為課程專題成果；目前未另行指定開放授權。
- Hyperledger Besu、相關套件及引用資料仍依各自原授權與來源條款使用。

# Proposal

## 研究動機

資源排程器必須在有限的 CPU、記憶體與運算節點之間分配工作。中央式排程器能由單一管理者快速維護狀態，但分散式、多方參與情境會遇到狀態同步與共同驗證問題。區塊鏈可讓多個節點共同保存資源分配紀錄，代價則是共識確認、節點通訊、運算與儲存成本。

本專題以實作和量測回答一個實際問題：在簡化資源排程情境中，區塊鏈共享狀態帶來的成本有多大？哪些觀察可由本次原型數據支持？研究不預設區塊鏈一定優於中央式方法。

## 研究目標

1. 建立中央式排程器與 Hyperledger Besu QBFT 鏈上排程原型。
2. 在一致工作負載下比較排程延遲、完成時間、吞吐量及資源消耗。
3. 分析邏輯 Worker 數、提交速率與 QBFT 驗證節點數變動時的結果。
4. 依據已完成的實驗，說明此原型的效能取捨、適用情境與限制。

## 研究問題

- **RQ1：** 邏輯 Worker 數量增加時，中央式與鏈上排程的效能如何變化？
- **RQ2：** 提交速率改變時，兩種排程器的吞吐量與延遲如何變化？
- **RQ3：** 增加 QBFT 驗證節點時，效能及 CPU、記憶體、網路、儲存成本如何變化？
- **RQ4：** 在本次測試條件下，共享狀態與可稽核紀錄是否值得其效能成本？

## 目前進度與簡要分析

- 已完成中央式基準與 Besu QBFT 排程原型，並完成固定 50 個工作的主要實驗；各主要設定以 3 個 seeds 重複。
- 已完成 1/2/4 個邏輯 Worker、5/10/20/40 jobs/s 提交速率，以及 4/7 個驗證節點的比較；另完成 10-job 流程驗證。
- 50-job、2 Worker、20 jobs/s 的三輪平均中，中央式吞吐量為 3.720 jobs/s、Besu 為 0.457 jobs/s；平均總耗時分別為 13.75 秒與 110.12 秒。
- Besu 在本機試驗的 5–40 jobs/s 負載區間，平均吞吐量約為 0.427–0.457 jobs/s；7 節點相較 4 節點只有小幅吞吐量差異，CPU、網路與資料成長較高。
- 結果來自單台 Apple Silicon MacBook 的 Docker 私有網路；Worker 為合約內的邏輯資源模型，並非多台實體機器，也沒有實際執行大量工作。
- 已完成的實驗結果、逐輪數據、分析與圖表見[實驗報告](results/experimental-results-analysis.md)。已放棄的 100-job 配對試驗不納入結論。

## 已完成工作範圍

本專題成果包含原型實作、50-job 三 seed 基準、Worker 數量比較、工作提交速率比較、驗證節點數比較、資源量測，以及本提案、實驗報告與期末簡報。報告中的所有量化結論均限定於上述已完成設定；未完成的資源競爭、故障與多機測試不作為研究結果。

## 參考資料

- [Hyperledger Besu Private Network Quickstart](https://docs.besu-eth.org/private-networks/tutorials/quickstart)
- [Hyperledger Besu QBFT Tutorial](https://docs.besu-eth.org/private-networks/tutorials/qbft)
