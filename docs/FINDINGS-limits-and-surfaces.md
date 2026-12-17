# 小米手環 8（m66, v1.8.124）— 軟體極限與越界存取／可利用面（靜態初查）

> 狀態：**初查（static-only，皆未實機驗證）**。此檔是 `docs/HANDOFF.md` §5 第 2–3 項的起點與測試清單。

## A. 已確認的「軟體極限」（硬事實）

| 面 | 極限/事實 | 來源 |
| --- | --- | --- |
| OS/應用 | HyperOS RTOS（非 VelaOS），**沒有 Vela 快應用**，第三方 JS 只存在「表盤 JS」型態（JerryScript ES5.1 系） | 之前機型矩陣＋韌體字串 `external\jerryscript` |
| JS API | 只有表盤/遊戲 API（`create_*`、`set_*`、EventMap、`vibrationMsg`、`create_timer`、`open_file/read_file/write_file`…）；**無 sensor/心率/網路 API** | 韌體 `sec04` API 名字表 |
| 感測 | accel 可（raw sensor subtype 53 只有 accel、約 100Hz），**gyro 不經 BLE 路徑送**（實測 0） | `band8_rawsensor.py` 實測 |
| 官方可改 | 表盤 bin（images/座標/文字/JS 模式）、官方韌體（CN↔Global 跨區可刷） | 之前驗證 |
| 安全 | 有 Secure Boot/Secure OTA 字串（Jerry 之外）；韌體包本身**無加密、無壓縮**、可任意切段解包 | 容器分析 |
| 資源 | 韌體 40 MB：程式碼 ~7–8 MB、資源/圖像 ~30+ MB（sec05/06/15 大段） | 段落大小 |

## B. 可越界存取候選（靜態假說，要驗）

排序依「可達性 × 可控輸入」：

1. **表盤 JS API 的長度/索引邊界**（最高價值）
   - `set_label_text(id, long_str)`、`set_obj_size/pos`、`create_*` 的 x/y/w/h/id、`set_line_point`、`set_multiple_line_point`、`create_multiple_line`
   - 這些 API 直接吃 JS 傳來的數值/字串；若 C 端拿去做圖片/畫布的 buffer 寫入而無夾（或 16-bit 溢位），可造成 heap/global buffer overflow
   - 驗法：真機送超界參數（如 y=65535、字串 4 KB）看是否 crash/畫花；再對 Ghidra 找對應 handler 的 clamp 是否存在
2. **`open_file/read_file/write_file` 路徑驗證**
   - 是否限制在 `/yaffs2_mount/ui/watchface/` 之下？可否 `../` 寫入 yaffs 其他路徑（設定檔、log.cfg、其他 App 的資料）
   - 韌體字串有 `/yaffs2_mount/...` 多路徑、未見 "invalid path" 類字串 → 值得優先追
   - 驗法：JS 用 `read_file('/yaffs2_mount/log/log.cfg')`、`write_file` 到別路徑看回傳/效果
3. **表盤 bin 解析（wfDef）**：offset/length 來自檔案（可控）；`Mi8WfBinTool` 在 wf6 就出現 index out of bounds（同 parser 在韌體端若無檢查＝可遞交惡意 bin 觸發 OOB 讀寫）
   - 驗法：Ghidra 找韌體 `watchface_load` 對應解析函式（字串 `watchface_load`、`wfEditInfo`、`class_type` 都在 sec04）
4. **BLE 協定解析**：subtype/長度/POD batch count 未經認證的輸入面少（要先 auth）；但已認證後 `RawSensorBatch`/`WorkoutOpenWatch` 等 parse 若無長度夾可觸發
5. **JerryScript 已知 CVE**：版本待確認（字串只看到 debug 檔名，無版本號）；若為 2.x 舊版有公開 bugs（如 array/proxy OOB）；需先確認版本號
6. **File 名稱/路徑注入**：`/yaffs2_mount/ui/watchface/data/%s`（%s 來自 watchface 名稱/資料來源）；可測長名
7. **hardware**：SWD 在開機後被韌體鎖（atc1441 指出需 reset pin），屬「需要物理」的 bypass，不是軟體漏洞

## C. 下一步驗收（對應 HANDOFF §5）

- [ ] 把 `sec03`/`sec04` 確切載入 Ghidra（Cortex-M4 Thumb）：抓 `set_label_text`、`open_file`、`write_file`、watchface 主解析的 xrefs
- [ ] 每個候選寫「可控欄位 → 為何越界 → 影響」；靜態不能定的留真機測試 script
- [ ] 真機前先備份表盤/韌體、知回復路徑（跨區韌體法已會）
- [ ] 確認 JerryScript 版本（看 `jerry-core` 版本字串或 build symbols）
- [ ] `wf6` 解包 bug 架構：先看 `Mi8WfBinTool` `readImageListBlock`；找出它吃的 header 假設是否也有利於韌體 parser 推測
