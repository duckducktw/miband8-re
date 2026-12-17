# 小米手環 8（m66, v1.8.124）— 開機（Renode）交接

> **狀態：未開機完成。** CPU 已在 Renode 跑起來（sec01 載入 0x200 + 自造向量表 + PWRCTRL stub），執行到約 0x409xx 後打到非存在位址／超出 SRAM 而走飛。
> 這份是「處理開機」的交接；韌體/逆向背景見同資料夾 `HANDOFF.md`、`FINDINGS-limits-and-surfaces.md`。
> 日期 2026-12-17（CST）。下一個 session 從 §4 開始。

## 1. 目前環境（都已就緒）

| 項目 | 路徑 | 備註 |
| --- | --- | --- |
| Renode 1.17.1 portable | `~/.hermes/cache/scratch/renode`（可重下 `renode-1.17.1.linux-portable.tar.gz`） | 內建 `platforms/cpus/ambiq-apollo4.repl` |
| 我們改的 platform | `sim/band8_apollo4_stub.repl`（= apollo4.repl + PWRCTRL Python stub + 0x4FFFF000 stub） | 跑 Renode 用這份 |
| 一鍵跑 | `sim/run_renode.sh` | `bash sim/run_renode.sh [sec.bin] [load_addr] [entry]`（預設 sec01@0x200 entry 0x201） |
| 本次 boot trace | `sim/boot_trace_rn4.log`（3253 行，從 `-e` 跑出來的） | 用來比對後續是否進步 |
| Ghidra（已裝＋已分析過全量韌體） | 執行檔 `~/Data/ghidra`；專案 `~/Data/ghproj/miband8fw.gpr`（import log：`~/Data/ghproj/fw_import.log`，702s） | 分析 sec01/sec04 xref 可以直接開；`tools/ghidra/*.java` 是之前寫的 Ghidra script（ApiXrefs2、DumpFuncs…） |
| 韌體/sections | `firmware/m66_1.8.124_full.bin`（40,163,769B, sha256 `987e8f5f…`）、`sections/sec01..20.bin` | 大檔不在 git（見 `.gitignore`），抓法見 `HANDOFF.md §2.2` |

Renode 備註：`-e` 要分開傳（分號串接有時不動作）；`cpu PC` 之類 monitor 印不出來——要 gdbstub（`machine StartGdbServer 3333`）或 Renode Python。

## 2. 做過什麼、結果是什麼

1. Renode `ambiq-apollo4.repl`：Cortex-M4F（96/192MHz）、MRAM 2MB@0x0、TCM 0x60000@0x10000000、shared SRAM 0x100000@0x10060000（=1.375MB，合 Apollo4 Blue Lite datasheet）、ADC/GPIO/IOM×8/RTC/Timer/UART×4/Security/WDT、**bootrom stub @0x08000000**、`cpu_complex` DAXI Python stub。
2. **第一次跑**（sec01 載 0x200、SP=0x10160000、PC=0x201、CPU Reset、`RunFor 0.02`）：
   - `cpu: Setting initial values: PC = 0x201, SP = 0x10160000` → 執行成功
   - `WARNING sysbus: [cpu: 0x204] WriteDoubleWord to non existing peripheral at 0x4FFFF000, value 0x789A0004`
   - `WARNING pwrctrl: Unhandled write to offset 0x4. Unhandled bits: [17] when writing value 0x120000`（bit17＝PWRENGFX）
   - 原始碼：sec01 前 24 bytes 是 `ldr r3,[pc,#0x48]; ldr r2,[pc,#0x4c]; str r2,[r3]` → 寫 `0x789A0004` 到 `0x4FFFF000`；然後 `ldr r3,[0x40021000+4]; orr #0x20000; str back`；再 poll `[0x40021000+8] & 0x20000`（delay loop），最後 `bl 0x19bc`。⇒ **sec01@0x200 的 reset code = unlock magic → enable GFX power domain → poll bit**。
3. **加 stub 後**（`sim/band8_apollo4_stub.repl`：pwrctrl 讀全回 0xFFFFFFFF；0x4FFFF000 stub）跑 `RunFor 0.1`，結果：
   - 走到 `cpu: 0x324`: `WriteDoubleWord to non existing 0x40090094 / 0x400900F8`（新缺周邊）
   - 隨後大量：`[cpu: 0x3CAD0] ReadDoubleWord from non existing peripheral at 0x1016031C`（1043 次）→ **讀在 SP 之上（0x10160000+0x31C）**；writer 0x3CAD0 / 0x40954 等
   - 出現 `WriteDoubleWord ... 0x10160218 / 0x101601C8`（各 62 次）→ **也在 SRAM 尾端之外**
   - 接著亂掉：0x2D0509、0xF06601、0xF06604、0xE000F15D、0xD1000054、0x2AA0454…（約 3244 條 missing access warning），最後 paused（RunFor 跑完，無 HardFault log）
   - ⇒ **可以跑很久，但後段位址不對**：不是缺周邊就是記憶體假設錯（或前面讀到 0xFFFFFFFF 讓 e.g. 判斷走岔）

## 3. 關鍵未解（開機卡點）

1. **sec01 到底是什麼、該載到哪**：目前 0x200 是猜的（為了空出 0x0 放向量）；sec01 開頭不是向量表，也找不到標準 16+IRQ 向量表（全 sec01/02/03 最長 odd-pointer run 10–12）。可能：
   - 這是**多段 boot（bootloader/APP 分離）**，sec01 不是 reset 映像；
   - 或**向量表在別段**（sec02？）／由程式動態設 VTOR；
   - 或 OTA 包內每段有自己的 header/load info（20 段表只有 id/size，無 load addr）。
2. **SRAM 邊界**：一直讀寫 0x10160000 以上（0x101601C8..0x1016031C）；要嘛是 SP 應更高（例如 shared SRAM 實際更大）、要嘛是 0xFFFFFFFF 讀值把指標弄壞。先試把 SP 改 0x10180000/SRAM 放大，再試。
3. **0x40090094/0x400900F8 是什麼**：在 0x4009_0000 區（Apollo4 週邊？），需要 stub 或看 datasheet；目前未知。
4. **0x4FFFF000 是什麼**（寫 0x789A0004/0x789A0003/0x789AFFFF 的 magic 區）：疑似 Ambiq/hardware 測試或解鎖位置，目前 stub 吞掉。
5. pwrctrl stub 全回 0xFFFFFFFF 可能太超過（bit 判斷會過頭）；需要正確的 bit 行為。

## 4. 下一步（照順序，每步都有可驗收）

A. **用 Ghidra 專案（`~/Data/ghproj/miband8fw.gpr`）找真正 entry**：
   - 搜尋 `0x4FFFF000`、`0x40021000`、`0x40090094` xrefs（用 `tools/ghidra/ApiXrefs2.java` 或 Ghidra Script Manager）→ 看誰呼叫、是不是同一 init chain；
   - 找 vector table 候選：在 Ghidra 用 `0x08000000` bootrom 呼叫關係、以及 "VTOR"（0xE000ED08 寫入）xref；
   - 驗收：指出一個「reset handler + 初始 SP + VTOR 設定」的位址證據。
B. **對 20 段猜 partition 並逐一試載**：
   - 實驗矩陣：sec01/02/03/04 各試 load at 0x0、0x10000000(TCM)、0x10060000(shared) … 搭配正確 SP/PC；每次 `RunFor 0.05` 觀察 missing access 位址型態是否變乾淨（<10 條 warning）。
   - 先修 0x40090094/0x400900F8：查 Ambiq Apollo4 datasheet memory map（Ambiq SDK headfile `am_reg_*`；網路上可得）→ 加 Python stub（read 回合理值，不要全 0xFFFFFFFF）。
   - 驗收：跑到一個 idle/loop，且警告只剩已知周邊（或 0 條）。
C. **開互動**：
   - 加 `machine StartGdbServer 3333` spawn gdb；Renode monitor telnet `-P 1234`（記得 `--disable-gui -P 1234` 才不會被 telnet 探測噪音干擾）；可單步、dump 記憶體、看 PC。
   - 驗收：能用 gdb 讀 PC/SP/記憶體，並跑過 0x3CAD0 這一關。
D. **真正的 UART 輸出**：Apollo4 uart0..3 在 0x4001C000..0x4001F000（PL011 模型）。把 UART0 連到 Renode console（`-e 'uart0 CreateFileBackend ...'` 或 `emulation …`），看 boot 訊息。
   - 驗收：看到任何 Boot log 字串（即可宣稱「開起來」）。

## 5. 陷阱（別重踩）

- `cpu` / `sysbus.cpu` 之類 monitor 指令在 `--disable-gui -P -1` 下沒印輸出；要讀 CPU 狀態就開 gdbstub 或直接用 Renode Python。
- Renode `-e 'A;B;C'` 用分號串有時只跑一部分 → **一個 `-e` 一條命令**。
- Renode 會在 port 1234 開 monitor telnet，被瀏覽器/別的服務打到會印一堆 "Could not tokenize"（不影響，但會嚇到）；加 `-P -1` 或換 port。
- `machine Reset` 不要用（會 warning：macro not registered）；用 `cpu Reset`。
- 不要 `bluetoothctl trust` 之類的手環操作（見 `HANDOFF.md §3`），本關卡不需要手環。
- 別把 `~/.hermes/cache/scratch/renode` 當 repo 內容 commit（70MB 工具）。

## 6. 檔案清單（本資料夾）

- `sim/band8_apollo4_stub.repl`：本輪用到的 platform（相對 renode 的 `@platforms` 路徑是引用內建檔的）
- `sim/run_renode.sh`：載 sec + fake vector + reset + RunFor
- `sim/boot_trace_rn4.log`：加了 stub 後的完整輸出（有警告清單可 grep）
- `sim/band8_try1_failed.resc`（舊）
- `../docs/HANDOFF.md`：整體逆向交接（韌體格式、JS API、限定、漏洞面、Ghidra…）

---

## 7. 2026-12-17 續 2：找到真正的 startup（base-0 佈局），跑到 TCM 後 HardFault

### 7.1 新事實（已驗證）

- **sec01 內 0x24820 是 Reset_Handler**（sec02 內同款 @0x586d0，字面常數同、位置差 0x33eb0）。反組譯（sec01 offset）：
  1. `r0=0xE000ED08; r1=0x18000; str r1,[r0]` → **VTOR = 0x18000**
  2. `ldr.w sp,[r1]` → **SP = [0x18000] = 0x1005095c**
  3. `CPACR(0xE000ED88) |= 0xF00000`（FPU CP10/11）
  4. `memset(0x10000000, 0, 0x60000)`（TCM 384K）、`memset(0x10060000, 0, 0x100000)`（SSRAM 1MB）
  5. copy .data：`0x5bba0 → 0x10005cf0`，len `0x1954`（0x5bba0 在 sec02 內 ⇒ **兩段連續載入**）
  6. copy TCM code：`0x18200 → 0x10000000`，len `0x31F0`
  7. clear bss：`0x10007648 .. 0x1005418c`
  8. `bl 0x68b4`（main：`bl 0x686c; bl 0x67dc; return 0`）→ 回來後 `bkpt #0`
- **0x18000 的表只有 2 個有意義的字**：`[0x1005095c, 0x59a5c]`，之後就是程式碼（0x18008 `push {r4,lr}`）→ **不是完整向量表**（沒有 NMI/HardFault/SVC/PendSV/SysTick 入口）。sec02/sec03 的 offset 0x18000 是純程式碼。
  - sec04 的 0x18000 有另一種 6 字表：`0x100853c0, 0x100106e4, 0x14099e34, 0x14018225, 0x259a60, 0x259a98`；其中 `0x14018225`→sec04[0x18224] 是真的 Thumb 程式碼 ⇒ **sec04 像是連結在 0x14000000（MSPI0 XIP aperture）**（0x14099e34 指到的是字串）。
- **Renode 重跑（`sim/band8_try5.resc`、平台 `sim/band8_apollo4_try4.repl`）**：sec01@0x0、sec02@0x454f4、`[0x0]=0x1005095c`、`[0x4]=0x24821`、`cpu Reset`、RunFor 0.1s
  - 平台新增：`ext_sram @0x10160000 size 0x78000`（Apollo4 詳細記憶體圖：0x10160000–0x101D7FFF Extended SRAM）、`gfx` Python stub @0x40090000（Graphics subsystem，吞讀寫回 0）
  - 全程 **0 條 missing peripheral 警告**（前輪那些缺周邊都不見了）
  - 執行到 TCM 程式碼（0x10000a80 起是正常 Thumb；`0x10000000` = sec01 0x18200）
  - 0.1s sim 後停在 **HardFault**：`xPSR=0x40000003`（IPSR=3）、`PC=0xEFFFFFFE`、`LR=0xFFFFFFF9`、`SP=0x100508b8`；堆疊 frame = `r0=1 r1=0x6267dfb8 r2=0 r3=0x100508e4 r12=0 lr=0x10000b33 pc=0x10000b30 xpsr=0x41000200`（frame 的 IPSR=0，可疑）
  - uart0 以 `uart0 CreateFileBackend @/tmp/uart0.txt true` 掛檔，0.1s 內 0 輸出
- **GDB 互動已打通**（§4-C ✅）：`sudo apt-get install -y gdb-multiarch`；resc 內 `machine StartGdbServer 3333` + `sleep 25`；`gdb-multiarch -batch -ex "target extended-remote localhost:3333" -ex "info registers" -ex "x/8wx 0x100508b8"` → 可看 PC/SP/LR/xPSR/堆疊 frame／記憶體。

### 7.2 下一個 session 從這開始

1. **追 HardFault**：0x10000b30 在 TCM 內（= sec01 0x18d30）。gdb 可在 0x10000000 落中斷、或 `b *0x10000b30` 看是否真停在那；懷疑是 **SVC/SysTick/PendSV 抓了 0x18000 表外的垃圾**（表只有 2 字）。→ 先確認「0x18000 表怎麼來的／完整 IRQ 表在哪」。
2. 找**完整向量表**：搜 16+ 個 odd code pointer 的區塊（注意 Ambiq 可能把 vector table 放在 TCM 由 bootloader 填）；`0x1005095c` 這種 SP-like 值還有誰寫（sec01 只 2 處：0x17fcc, 0x18000）。
3. **sec04 載到 0x14000000**（XIP）：Renode 平台要加 MSPI0 aperture 記憶體（先加 0x14000000 size 0x4D0000 即可），試著跑 sec04。
4. 別再走「sec01 載 0x200、SP=0x10160000」的舊路（§2-3 的推測）；正確是 base 0 + Reset_Handler。

### 7.3 本輪檔案

- `sim/band8_apollo4_try4.repl`（= stub + ext_sram + gfx stub）
- `sim/band8_try5.resc`（base-0；RunFor 0.1，無 gdb）、`sim/band8_try5gdb.resc`（+ StartGdbServer 3333 + sleep 25）、`sim/band8_try6.resc`（+ uart0 file backend）
- 仍要 `cd ~/.hermes/cache/scratch/renode && timeout 90 ./renode --disable-gui -P -1 <resc>`（-e 串接會卡）

---

## 8. 續 3：HardFault 定位（gdb 斷點追到 blx 垃圾）

### 8.1 手法

- `sim/band8_gdbbp.resc` = setup + `cpu Reset` + `emulation RunFor "0.001"`（跑到 memset）→ `machine StartGdbServer 3333` → `sleep 60`
- gdb：`gdb-multiarch -batch -ex "target extended-remote localhost:3333" -ex "hbreak *<addr>" -ex "c" -ex "info registers ..." -ex "x/8wx \$sp" -ex "detach"`
- **坑**：多個 renode 同時活著會佔 3333 → gdb 連到舊的，然後 "Remote connection closed"。每次跑前 `pgrep -x renode | xargs -r kill`。
- 0x10000af6 這種 TCM 位址下 hbreak 正常；「中段位址」（0x10000f66）下 hbreak 後 `c` 會回 "Cannot execute this command while the target is running"（疑似 gdb 非同步模式 + Renode gdbstub 的雷）——用「實際會被執行的位址」下點（如 0x1000105a）。

### 8.2 HardFault 的真相（不是向量表）

1. 停 0x10000af6：`r0=1 r4=1 LR=0x1000105f SP=0x1005093c`
   - 函式 0x10000af6：`push {r4,r5,r6,r7,lr}; sub sp,#0x4c; r4=r0; ldr.w r2,[r0,#0x118]; ...`
   - 0x10000b18：`ldr r1,[r4,#12]; ldr.w r6,[r4,#0xa0]; mul.w r1,r5,r1; mov r0,r4; bl 0x10000a64; mov r1,r0; add r3,sp,#8; movs r2,#0; mov r0,r4; blx r6`
   - **r6 = [r4+0xa0]**；r4=1 ⇒ 讀到位址 0xa1 的程式碼位元組 = **0x6df00046** → `blx 0x6df00046` → HardFault。
   - stacked frame：`pc=0x10000b30`（= blx r6）`lr=0x10000b33`（=0x10000b32）✓
2. 上一層：0x10000f66 函式（`push.w {r4-r8,lr}; sub sp,#0x40; ...`）內 **0x1000105a `mov r0,r4; bl 0x10000af6`**；r4=r0=1。frame 的 saved LR 區（0x1005097c..）全 0。
3. 再上一層：0x1000105a 命中時 `LR=0xb1eb`（return 0xb1ea）→ 函式 **0xb1e0** (`push {r4,lr}; mov r4,r0; bl 0x2aee4; ...`) 的 `bl 0x2aee4`。
4. **0x2aee4 是 thunk**：`5ff800f0`（`ldr.w pc,[pc,#0]`）+ `.word 0x10000f8d` → 跳到 **TCM 0x10000f8c**——也就是 0x10000f66 函式的「中段」(= 0x10000f88 `ldr r3,[r4,#0x120]` 之後的 `cmp r3,#0`)，不是函式頭。
   - sec01 0x2ae1c..0x2aef4 共 **28 個**這種 thunk（每 8 bytes），全部指 TCM 0x100000xx–0x10002xxx；很多都落在函式體中段（如 0x10000f8c、0x10000f95、0x10000ee8、0x10001028…）。
5. r0=1 的來源：**0x686c**（main 0x68b4 第一個 bl）裡 `0x686e bl 0xb1d0`（開 FPU）→ `0x6872 movs r0,#1; 0x6874 bl 0xb1e0`。r1=0x1005418c、r2=0xf00000、r3=0xE000ED00（進 0xb1e0 時）。

### 8.3 判讀／假說

- 這個 TCM blob（0x10000000，12.7KB，從 sec01 0x18200 複製）是「給 0xb1e0 這族 wrapper 呼叫的 TCM 例行程式」；thunk 是「呼叫到 TCM copy」的引導。
- 但 thunk 目標都是「函式中段」→ 兩種可能：
  1. TCM blob 的入口約定本來如此（被呼叫的 routine 期待 r4 已由 wrapper 設好 = context pointer）⇒ 那 **0xb1e0 傳 r0=1** 就變成本來就該是重點：它期待 r0 = 某個物件，而它拿到 1。
  2. thunk 目標有系統性偏移（TCM copy 來源/位址錯）→ 比對 28 個目標相對「最近的函式頭」距離，若一致（例如都 +4）就能定。
- 注意起始 r4=1 是 `mov r4, r0` 的 1（不是記憶體）。0xb1e0 內部把 r4 當「enable 旗標」用（`cbz r4, ...` 選 0x80000000/0x40000000 寫某控制暫存器 [r3+0x34]），所以 r0=1 可能是「enable」的 boolean！

### 8.4 下一個 session

1. **比對 28 個 thunk 目標 vs 函式頭距離**（用 Ghidra 的函式清單或 capstone 找 push 邊界）→ 若一致偏移 → TCM copy 位址/長度線索。
2. 若 thunk 是對的 → **為什麼 r4=1 會被當 ctx 指標**：0x686c 這支 init 為何 `movs r0,#1`？看 0xb1e0 是不是 `am_hal_pwrctrl_*`（控制暫存器寫 0x40000000 到 [r3+0x34] 像 PWRCTRL 某 bit 開關）。
3. 補周邊（MCUCTRL/RSTGEN/SECURITY/WDT…）正確回值：`SilenceRange 0x40020000-0x40020FFF` + `0x47FF0000-0x47FF0004` 目前直接回 0（不是 missing 警告）→ 讀值 0 可能讓 init 走錯分支、留下沒初始化的物件（r0=1 的遠因）。
