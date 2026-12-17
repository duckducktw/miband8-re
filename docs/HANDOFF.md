# 小米手環 8（m66）逆向 — Handoff

> 開機（Renode 模擬）部分見同資料夾 `BOOT-HANDOFF.md`。

> 狀態：**進行中（未完成）**。真正「整個逆向做完＋找出可越界利用漏洞」**還沒做完**；本文件是交接點，列出已驗證事實、檔案、規則與下一步驗收條件。
> 日期：2026-12-17（CST）。下一個 session 直接照 §5 開工。

## 1. 這是什麼

- 目標裝置：**Xiaomi Smart Band 8 國行標準版**，型號 `M2239B1`、韌體 `1.7.230`（裝置現況；原廠已停更，最新 CN 為 `1.8.124`）
- 起點：使用者要「讓手環能跟電腦配對／能改功能」→ 已解決（見 §2 第 1 條）
- 現正進行：**韌體（CN `m66` v1.8.124 全量包）靜態逆向**，盤點「軟體上限、越界存取/可利用面」
- 本輪產物目錄：`~/Data/Dev/miband8-re/`（約 97 MB）；工作檔留在 `~/.hermes/cache/scratch/`（會被清，重要東西已複製過來）

## 2. 已驗證結果（權威版，勿重測）

### 2.1 已打通：電腦端 BLE + auth（已完成，不是本輪重點）
- 手機要先在 **大陸版「小米運動健康」`com.mi.health`** 完成綁定（全球版 Mi Fitness 目錄沒有此機的 product id：機是 CN `miwear.watch.m66`，pid `0x2E26`=11814；全球版產品目錄 Band 8 是 `0x2E29`=11817，故永遠掃不到）
- **AuthKey = log 裡最新的 `encryptKey`（32 hex）**，餵 Gadgetbridge 時要加 `0x` 前綴。log 在 `XiaomiFit.main.log` 的 RRLog JSON 裡，綁定後會換一把（舊的把 handshake 失敗）。
- 手機端：Gadgetbridge（`nodomain.freeyourgadget.gadgetbridge` 2026.11.1）輸入 `0x`+key → 成功連線（`Authenticated, further communications are encrypted`、電量 100%）
- 電腦端：`scripts/band8_v1.py`（bleak + 自編 protobuf + dbus-next BlueZ agent）：完整跑過 auth（nonce→deviceVerify→appConfirm→subtype 27），讀到 **電池 100%、型號 M2239B1、韌體 1.7.230**。
- 關鍵坑（詳見 `ble-peripheral-ops` skill 的 `references/xiaomi-band-ble.md`）：
  - ACK 要寫回 **0x51**（收到通知的那個特徵）；寫 0x52 會讓手環無視後續命令（auth 還是會過）；0x51/0x52 都要訂閱
  - BlueZ 連前要自建 **SMP agent（NoInputNoOutput）**，不然手環 Security Request 等 30s 斷線；不要先 `bluetoothctl trust`（會自動搶線）
- 已驗證 **raw sensor（sleep 感測）**：`band8_rawsensor.py` 用 Health type=8 subtype=26（sport=810 合成運動）→ 收到 subtype 53 RawSensorBatch，**只有 accel（8 個樣本，100Hz 級），gyro=0**；proto 註解說 gyro 欄位是 Mi Band 10 才送。→ 官方/GB 路徑**拿不到陀螺儀**；accel 那條不穩（只收到 1 批，從沒收到 WORKOUT_WATCH_OPEN subtype 30）——待調。

### 2.2 韌體包（固件逆向對象）
- 下載源：`hrk666666/firmware-archives-public`（本站 data.json 快照 `firmware/fwdata.json`，每日同步）
- 檔：`firmware/m66_1.8.124_full.bin`，**40,163,769 bytes**，sha256 開頭 `987e8f5f`（全量 CN v1.8.124）；另有 1.8.124「from 1.7.230」增量 9 MB（archive 上有 URL，未下）
- **容器格式已解**（自訂，非簽章擋死）：
  - 檔頭 magic `0x12345678`（`78 56 34 12` LE）
  - 段表在 **0x98**，每筆 stride **0x90**、共 **20 筆**（type 欄 `0x0201NNNN`：低 16 位元是 section id 1..20；每筆有 hash、len×2）
  - 資料起點 **0x120c**；依 id 升序排；20 段合計 40,159,149 bytes（餘 4620＝表頭）
  - **沒加密、沒壓縮**：ARM Thumb 碼與字串直接可見
- 已切段：`sections/sec01.bin` … `sections/sec20.bin`（sizes：sec01 283892、sec02 980688、sec03 1691408、sec04 5040048、sec05 4763556、sec06 11160865、sec07 3519198、sec08 359095、sec09 450410、sec10 273182、sec11 399911、sec12 199232、sec13 422153、sec14 839787、sec15 7137578、sec16 3823、sec17 2143、sec18 219060、sec19 409600、sec20 2003520）
- 初步定位：
  - `sec01`/`sec02`：程式碼（字串有 FreeRTOS、`/yaffs2_mount` 路徑）
  - `sec03`：程式碼＋**JerryScript**（`D:\rel\WB6575A_dev\external\jerryscript\...`）＋運動演算法（`xiaomi_frisbee_sport_version`、`Init_gyro`、`g: %f,%f,%f`）
  - `sec04`：程式碼＋**JS 表盤 API 綁定表**
  - `sec15`：資源（內含 **7 個官方表盤** magic `5A A5 34 12`）
  - `sec20`：JS 執行期原始碼（`class EventMap`、`addEvent`、`saveDataToFile/readDataFromFile` 等，已存 `artifacts/fw_js_prelude.js`）
  - 其餘（sec05/06/07/08..14/16-19）：尚未分類（多為圖像/字型/資源可能）

### 2.3 表盤
- 韌體 `sec15` 內嵌 7 個官方表盤（magic `5A A5 34 12` → offsets `0x1c6cf1e`… `0x1ee47e0`）：活力跑道、復古拼貼、一抹韻律、呼吸之間、黑白簡約、彩色動力、活力數字
- 已抽到 `watchfaces/wf0..6.bin`（wf6 是尾段，長度/邊界尚待釐清）
- 用 `Mi8WfBinTool`（`tools/Mi8WfBinTool.java`，已 `javac`）解：**wf0–wf5 成功** → `watchface_unpacked/wfN_out/wfDef.json` + `images/` + `images_aod/`；全是普通元件（element/widge_dignum/widge_imagelist/widge_process/widge_pointer），**沒有 JS 模組**
- **wf6（活力數字）已解開（2026-12-17 續）**：兩件事
  1. 長度：wf6 起點 0x1ee47e0（32393184）之後的資料一路延伸到**整包韌體檔尾**（7,770,585 bytes，涵蓋 sec15 尾＋sec16–20 區段）；舊 `wf6.bin`（5132439）是從 section 邊界硬切所以第一個 image 就 OOB。舊檔留為 `watchfaces/wf6_truncated_5132439.bin`，`wf6.bin` 換成 7,770,585 全長。
  2. 工具 bug：`readImageListBlock` 把 `alpha` 硬寫 `true`，但 sign=3 的清單是 16-bit（2 byte/px）。改 `decodePixels(..., sign != 3, sign)` → wf6 解出（2 面、218 張圖、0 缺檔；`watchface_unpacked/wf6_out/`）

### 2.4 JS 表盤 API（韌體 sec04 抽到的完整名單；比網路文件完整）
控件：`create_img`、`set_img_src`、`create_img_with_angle`、`create_label`、`set_label_text`、`set_label_font`、`set_label_color`、`set_label_content_center`、`set_label_content_align`、`create_obj`、`create_obj_with_style`、`set_obj_size`、`set_obj_pos`、`set_obj_click`、`set_obj_hidden`、`set_obj_display`、`set_obj_style`、`remove_obj_style`、`set_obj_long_pressed_repeat`、`set_obj_pressed`、`set_obj_pressing`、`set_obj_released`、`set_obj_del`、`drag_event_handler`、`get_obj_x`、`get_obj_y`、`refr_obj_pos`、`create_btn`、`create_arc`、`set_arc_*`、`obj_modify_value`、`create_line`、`set_line_*`、`create_multiple_line`、`set_multiple_line_*`、`clear_multiple_line_point`、`set_line_dash_width`、`set_line_dash_gap`、`create_style`、`set_style_opa`、`set_style_bg`、`reset_style`、`rotate_90_degrees`、`move_horizontal`、`move_vertical`
事件/系統：`addEvent`、`registerEvent`、`EventMap`、`reg_event_callback`、`get_event_src`、`get_event_code`、`create_timer`、`exit_game`、`get_js_parent`、`my_pow`、`my_sqrt`、`my_round`、`rand_num`、`print`、`require`、`vibrationMsg`（可震動）、`acquire_screen_lock`、`release_screen_lock`
檔案：`open_file`、`close_file`、`read_file`、`write_file`
遊戲專用：`game_pcob_init`、`game_acc_time_init`、`c_TextforPunch`、`del_TextforPunch`、`set_pier1_posy`、`get_x2_value`、`set_longpress_repeat_flag`、`get_longpress_repeat_flag`、`set_animal_over_flag`、`reset_line_growth_dir`、`set_line_growth_step`、`getMaxGData`、`getMaxMsData`
- **沒有 sensor / 加速度計 / 心率 / 網路 API**（與 raw sensor 實測一致）
- JS 引擎是 **JerryScript ES5.1 系**（韌體字串），加上上面 prelude 的 `EventMap` 等自訂 runtime；官方 4 個「小程序表盤」就是跑在這套上

## 3. 必須遵守的規則（不要再犯）

- **不要把 auth key／token／SN 貼進對話或文件**：key 在 `~/.hermes/cache/scratch/wlog/band8_keys_v2.txt`（最新 `encryptKey`）與 log 裡；文件只寫路徑。
- 手環 auth key 會因重新綁定而輪替（log 內會出現新舊兩把）：**用最新那把**；餵 GB 要 `0x` 前綴。
- 測 PC 直連前要 `pm revoke` 手機 `com.mi.health` 與 `nodomain.freeyourgadget.gadgetbridge` 的 `BLUETOOTH_SCAN/CONNECT` 並 `am force-stop`（不然 App 會自動回連、PC 掃不到）；**測完 `pm grant` 還原**。
- 不要 `bluetoothctl trust` 這支手環（會讓 BlueZ 自動重連搶線）。
- 不要用 `pkill -f <樣式>`（會殺了 compat 的 shell 自己）。
- 韌體檔很大（40 MB）；copy/commit 前注意不要 `git add -A` 所在的大目錄。
- 不要改使用者手機/手環狀態才「順便」測；測完把權限還原、合成運動以 PAUSED→FINISHED 關閉。

## 4. 檔案地圖（`~/Data/Dev/miband8-re/`）

| 路徑 | 內容 |
| --- | --- |
| `firmware/m66_1.8.124_full.bin` | CN m66 v1.8.124 全量韌體（40 MB） |
| `firmware/fwdata.json` | 固件 archive 快照（含增量包 URLs） |
| `sections/sec01..20.bin` | 容器切好的 20 段（§2.2） |
| `watchfaces/wf0..6.bin` | 7 個內嵌官方表盤（wf6 已修：全長 7770585 bytes；舊截斷檔 `wf6_truncated_5132439.bin`） |
| `watchface_unpacked/wf0_out..wf5_out/` | Mi8WfBinTool 解包結果（wfDef.json + images/） |
| `artifacts/fw_js_prelude.js` | 從 sec20 抽的 JS runtime 原始碼（EventMap/addEvent/saveDataToFile…） |
| `tools/Mi8WfBinTool.java` | 表盤 bin 解/打包工具原始碼（javac 編譯後用；已修 `readImageListBlock` alpha=sign!=3） |
| `tools/ghidra/*.java` | Ghidra headless 腳本（ApiXrefs2 掃字串 xref、RefsTo 查單一位址 xref、DumpFuncs 列/解譯函式） |
| `scripts/band8_v1.py` | PC 直連 auth + battery/deviceinfo（已通） |
| `scripts/band8_rawsensor.py` | PC 觸發 raw sensor（accel only） |
| `~/.hermes/cache/scratch/wlog/` | 小米運動健康 log（含 key；**不入 repo**） |

重跑：`cd tools && javac Mi8WfBinTool.java && java Mi8WfBinTool unpack ../watchfaces/wf0.bin ../out mi8`

## 5. 下一步（未完成，依序）

1. ~~**wf6 解包**~~ ✅（見 §2.3：長度切到檔尾 + `readImageListBlock` alpha 修正；7/7 表盤可解）
2. **韌體逆向（Ghidra）**：`sec03`、`sec04` 載入 Ghidra（ARM Cortex-M4 Thumb, base 需對）→ 目標：找到 IMU 驅動/取樣點、JS API 實作、feature flag、以及 **可越界的輸入面**。驗收：能指出每個 API 的解析函式位址與是否做長度檢查
3. **漏洞／可利用面清單**（使用者要的「越界存取」）：重點查
   - JS API 的長度/索引檢查（`set_label_text` 字串長度、`set_obj_pos` 座標、`create_*` 的 id/w/h、line/imagelist 數量）→ 有無 buffer overflow
   - `open_file/read_file/write_file` 的路徑驗證（可否 path traversal 寫 `/yaffs2_mount` 以外檔案、覆寫設定/資源）
   - 表盤 bin 解析（`wfDef` 的 offset/length 是否邊界檢查；`Mi8WfBinTool` 的爆點可能就是韌體同款 parser 的線索）
   - BLE 協定（RawSensorBatch/batch count、command subtype）的長度檢查
   - JerryScript 版本已知 CVE（對比韌體字串的版本/年份）
   - 驗收：每個候選寫「入口 API／欄位、可控制的值、為何越界、影響（僅靜態推理可標未驗證）」
4. **自訂 JS 表盤**：拿官方 4 小程序表盤當模板（不在這包全量裡）或自造 `type_element_js` 區塊；用 `vibrationMsg`＋`create_timer` 做「震動＋計時」測試表盤 → 驗收：真機可開、會震動
5. **raw sensor 再調**（2026-12-17 深夜新測，見 §5.2）：找為什麼只來 1 批、WORKOUT_WATCH_OPEN 從不出現；試 `supportedVersions=2`（→0 批，排除）、不要送 45/49（SAA-faithful 版送 49 ticker→0 批）、Gadgetbridge 原始碼流程已試完→仍未連續

## 5.1 目前靜態分析環境與初步結果（2026-12-17 續）

- Ghidra 12.2 裝在 `~/Data/ghidra`（`support/analyzeHeadless`；不要放 /tmp，tmpfs 7.4G 滿了會 Disk quota exceeded）。
- 專案 `~/Data/ghproj`，程式 `miband8fw` = 整包 `firmware/m66_1.8.124_full.bin`（base 0，ARM:LE:32:Cortex，BinaryLoader）。
  跑法：`cd ~/Data/ghidra && MAXMEM=6G ./support/analyzeHeadless ~/Data/ghproj miband8fw -import <fw> -processor ARM:LE:32:Cortex -loader BinaryLoader -loader-baseAddr 0x0 -analysisTimeoutPerFile 3000`
  post-script 跑法：`-process miband8fw -noanalysis -scriptPath /tmp/ghscripts -postScript ApiXrefs.java`
- 位址空間＝檔案偏移：韌體內有些資料表（如檔案 0x4e4844 的 (ptr,len) 字串表）直接存**檔案絕對偏移**（例 0x3bce7c），以此為基準對照。
- sec04 API 名字字串（`set_label_text` 0xea970、`open_file` 0xeab88、`write_file` 0xeabac、`read_file` 0xeaba0、`vibrationMsg` 0xeaed4…；檔內偏移 0x3bd650 起）——
  **整包映像（flat）也 0 筆 xref**：無 u32 指標（整包 fw 搜 0x3bd650 0 筆）、capstone 掃 PC-relative ADR/LDR 無命中、無 movw/movt、常見 hash（fnv1a/fnv1/djb2/sdbm/crc32/*31）無命中；0x3bc000–0x3be000 全區非 flow xref 只有 12 筆（全是各函式自身 literal pool 載入，與字串無關）→ 字串 blob（約 0x3bc1a4 起）**唯一**被指到的地方是那張分塊 (len,ptr) 表（0x4e2e60 起、1626+ 筆、ptr 檔絕對偏移連號接續整個 blob）。推測＝log/字串字典（按索引取用，代碼只帶 index）或 debug 名表；API→函式對應還沒著落。
- 該「(len,ptr) 表」其實**不是字串字典**：表在 0x4e2d18–0x50bc90（20975 筆，每筆 8 bytes、ptr 檔絕對），抽樣內容是**混合的程式碼/資料 chunk**（例 chunk1 0x37235f 是 Thumb 指令、chunk500 0x39c97a 亦然）→ 像 firmware 區塊索引/校驗/hotpatch 表，非字串用。整包 fw 內找不到任何指向 API 名字字串的指標（含 thumb bit 變體、±128 近值、literal/movw/movt、PC-relative）→ 靜態角度**這些名字沒有任何使用點**（可能純 debug/名稱表）。
- JerryScript：依字串（async/promise/typedarray/regexp 檔名）＋ prelude 用 ES6 `class`/`let` → 應是 JerryScript 3.x（非舊 2.x 易中 CVE 版）。

## 5.2 手環端 raw sensor 再測（2026-12-17 深夜）

- 前置：手環會被手機 App 搶線 → 先 `adb shell pm revoke <pkg> BLUETOOTH_SCAN/CONNECT` + `am force-stop` 兩個 pkg（com.mi.health、GB）後 PC 才掃得到（實測 revoke 後立刻出現 fe95 廣播）。測完已 `pm grant` 還原。
- Key：`XiaomiFit.main.log` 有 2 把 `encryptKey`（29 筆重複、2 個 distinct）；`band8_keys.txt` 原本是第 1 把 → `WRONG KEY (hmac mismatch)`；用**第 2 把**（後出現的）auth 成功（battery 92% state 2），已寫回 `band8_keys.txt`。
- 對照 Gadgetbridge 原始碼 `XiaomiSleepAsAndroidManager.java`（codeberg master）：流程 = FINISH(status 3)→等 500ms→(若有 HR 請求) 送 8/45 REALTIME_STATS_START→STARTED(status 0)→stats ticker 立即送 8/49 workoutStatsPhone{durationSeconds, heartRate 255, calories 0, distance 0}（前 10s 每 1s、之後每 5s）→24s keepalive 重送 status 0→30s 沒批次重啟（最多 3 次）；收到 8/30 要回 workoutOpenReply{code 0, selectedVersion 2, gpsAccuracy 2}。
- 照該流程重寫（`/tmp/xiaomi-band8-saa.py`，`--raw-seconds 40`）：**raw_batches=0**、open_requests=0；subtype 26 echo×2、subtype 50 workoutStatsWatch hr=0 一次、stats 送 16 次。加 `--raw-realtime`：多收到 **subtype 47 REALTIME_STATS_EVENT 一次**（HR 也 0），仍 0 批。
- 舊流程（skill script，`--raw-seconds 12`）連跑 3 次：1 批（5 樣本）/ 1 批（8 樣本）/ 0 批 → 不穩、最多 1 批且是部份 batch。
- 其他變體：supportedVersions=2 → 0 批；「等收到 8/50 才送 49」→ 0 批；不送 49/45（舊流程）→ 偶 1 批。
- 結論（Band 8 1.7.230）：band 不發 8/30（WORKOUT_WATCH_OPEN），raw 只來 1 個不完整批次（5 或 8 樣本、10 筆/批的協定）就沉默。GB 的 SAA 流程可能只對新款/其他 sport 代碼有效；下一步可試：不同 sport id（非 810）、WearOS/其他 handshake、或先由 band 端開 workout。
- **Ghidra 常數 xref 掃描**（`tools/ghidra/ConstantsRefs.java`；BOOT 線要的）：
  - `0xE000ED08`（VTOR）被 3 個 reset 樣函式引用：`FUN_0000f73c`（flat 0xf73c，sec01 區）、`FUN_00066d5c`（0x66d5c，sec02 區）、`FUN_00179fac`（0x179fac，sec03 區）→ 三段各有一套 startup（`FUN_0000f73c` 反編譯＝set MSP from VTOR、enable IRQ/FIQ、DSB/ISB、SVC）。
  - `0x4FFFF000`：literal `0x1258`（無 xref）、`0x1448`（被 `FUN_004a1be4`、`FUN_004a1ff0` DATA 引用；`FUN_004a1be4` 反編譯是大型物件初始化，非明顯 boot magic）。
  - `0x40090094`：找不到 literal（應是基址+位移動態算出）。
- **Renode 續測（pwrctrl PythonPeripheral 記錄版，`sim/ambiq-apollo4-band8.repl`＋`sim/band8_try3.resc`）**：`SilenceRange` 語法是 `<起點 大小>`（不是兩個位址）；`sysbus SilenceRange <0x4FFFF000 0x1000>` 之後 0x4FFFF000 warning 消失。pwrctrl stub 記錄到：read 0x4→0、write 0x4=0x20000、read 0x8→0、read 0x0→0，之後 PC=`0xEFFFFFFE`（走出記憶體）。→ pwrctrl 回值/行為還要按真正的 Ambiq PowerController 語意補（不是亂回 0）；改用 `sim/band8_apollo4_stub.repl`（另一位寫的 `band8_apollo4_try4.repl` 有 read 回 0xFFFFFFFF 版）。

## 6. 建議先讀的技能

- `ble-peripheral-ops`（`references/xiaomi-band-ble.md` 有前兩輪全部細節：auth、0x51 ack、BlueZ agent、raw sensor 實測）
- `turnstile-bypass-real-chrome-cdp`（先前下載 APK 被 Turnstile 擋的教訓）
- `android-device-ops`（adb / 手機權限還原）

---

## 附：Renode 全系統模擬進度（2026-12-17 晚）

- Renode 1.17.1 portable 在 `~/.hermes/cache/scratch/renode`（70MB；可重新下載 `renode-1.17.1.linux-portable.tar.gz`）
- Renode 內建平台 `platforms/cpus/ambiq-apollo4.repl`：Cortex-M4F 96MHz、MRAM 2MB@0x0、TCM 0x60000@0x10000000 + shared SRAM 0x100000@0x10060000（合計 1.375MB，與 Apollo4 Blue Lite 相符）、ADC/GPIO/IOM×8/timers/UART×4/pwrctrl/security/WDT/bootrom stub
- 已把 `sec01.bin` 載到 0x200 並在 0x0 造 vector（SP=0x10160000, PC=0x201）→ `cpu Reset`→`emulation RunFor 0.02`：**成功執行**，log 顯示
  - `cpu: Setting initial values: PC = 0x201, SP = 0x10160000`
  - `WARNING sysbus: [cpu: 0x204] WriteDoubleWord to non existing peripheral at 0x4FFFF000, value 0x789A0004`
  - `WARNING pwrctrl: Unhandled write to offset 0x4. Unhandled bits: [17] when writing value 0x120000`
- 重跑：`bash ~/Data/Dev/miband8-re/sim/run_renode.sh [section.bin] [load] [entry]`
- 注意：Renode `-e '...'` 分號串接有時腫；分開多個 `-e` 較穩；`cpu PC` 之類 monitor 印不出來（要 gdb or python）
- 下一步：加 `SilenceRange <0x4FFFF000,0x4FFFFFFF>`（或 stub）解掉第一個缺周邊；pwrctrl 要補 PWRENGFX(bit17) 行為（否則可能 poll 不到卡住）；之後看 sec01 會走到哪（UART 輸出）再決定要補哪些周邊（display/touch/IMU/PPG/PMU/BLE）
- 續測（23:26）：`-e 'sysbus SilenceRange 0x4FFFF000 0x4FFFFFFF'` 這種寫法會讓 renode 卡住不再輸出（40s timeout 只到 Loading block）——要用 .resc 檔（`band8_try1_failed.resc` 樣式）別用多個 -e，或改在 repl init 內加。BLE：`bleak-probe.py --scan 10 --name Xiaomi` 掃 21 台 0 台小米（手環不在範圍或連著手機）→ 手環端實驗目前不可做。
