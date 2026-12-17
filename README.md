# miband8-re — 小米手環 8（m66, CN, v1.8.124）韌體逆向 / Renode 模擬筆記

小米手環 8（型號 M2239B1、國行版代號 `miwear.watch.m66`、SoC Ambiq Apollo4 Blue Lite、HyperOS RTOS）的韌體靜態逆向與 Renode 開機模擬紀錄。
目前狀態：**韌體容器/段落已解、官方表盤已解包、JS API 已抽出；PC BLE auth 已通（外部另記）；Renode 能 CPU 跑起來但尚未完成開機**（見 `docs/BOOT-HANDOFF.md`）。

## 文件

- [`docs/HANDOFF.md`](docs/HANDOFF.md) — 總交接：已驗證結果、規則、檔案地圖、後續（韌體格式、segments、表盤、JS API、PC auth 摘要）
- [`docs/BOOT-HANDOFF.md`](docs/BOOT-HANDOFF.md) — **開機專題交接**：Renode 環境、已跑到哪、卡點與下一步驗收
- [`docs/FINDINGS-limits-and-surfaces.md`](docs/FINDINGS-limits-and-surfaces.md) — 軟體極限／越界面候選（靜態初查）

## 目錄

| 路徑 | 內容 |
| --- | --- |
| `docs/` | 交接與發現 |
| `scripts/` | PC 端 BLE：`band8_v1.py`（auth + 電池/裝置資訊）、`band8_rawsensor.py`（raw accel 測試） |
| `sim/` | Renode：`band8_apollo4_stub.repl`、`run_renode.sh`、`boot_trace_rn4.log` |
| `artifacts/fw_js_prelude.js` | 從韌體抽出的 JS runtime prelude（EventMap/addEvent/saveDataToFile） |
| `firmware/`、`sections/`、`watchfaces/`、`watchface_unpacked/` | **大檔，未入 git**（見 `.gitignore`）；抓法與 hash 見 `docs/HANDOFF.md §2.2` |
| `tools/ghidra/` | Ghidra script 草稿（Analysis 用） |

## 快速跑 Renode

```bash
# 需 Renode 1.17.1 portable；預設放在 ~/.hermes/cache/scratch/renode（或設 RN=）
bash sim/run_renode.sh            # 預設 sec01@0x200, entry 0x201
```

## 注意

- 不要把 auth key／token／序號寫進 repo；相關路徑見 `docs/HANDOFF.md §3`。
- 這份 repo 只含研究筆記與小程式；韌體本身請用檔案內來源網址自行取得。
