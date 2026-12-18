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

---

## 9. 續 4：破案——正確載入位址是 **0x17000**（整包=flat 映像）；跑到 NVIC 掃描時 Renode NVIC 崩潰

### 9.1 關鍵突破：base = 0x17000（`位址 = 套件檔內偏移 + 0x17000`）

前幾輪「base 0 / 0x200」都是錯的。證據：
- Apollo4 SDK linker script：`MCU_MRAM ORIGIN = 0x18000`（前 0x18000 是 SBL 區），`KEEP(*(.isr_vector))` 放映像最前面 → **vector table 在 0x18000**。
- 套件檔 **pkg 0x1000**（在 0x120c header 內）是一個**完整向量表**（~100 項）：`[0]=0x10005cf0`（= _sdata，stack top 剛好貼在 .data 前 ✓）、`[1]=0x3ca2d`、`[2]=0x3ca1d`、`[3..6]=0x3ca1f`、`[11]=0x267f1`(SVC)、`[12]=0x3ca29`、`[14]=0x26891`(PendSV)、`[15]=0x268f5`(SysTick)，其餘 0x3ca29 為 default。
  - 取 **X = 0x3ca2c − 0x24820（我們的 Reset_Handler sec01 偏移） = 0x1820c**… 但 pkg 0x1000→0x18000 ⇒ X−0x1000 = 0x17000 ⇒ **X=0x18000**? 對：`pkg_off + 0x17000`：pkg 0x1000→0x18000 ✓；Reset 0x3ca2c→pkg 0x25a2c = sec01 0x24820 ✓；NMI 0x3ca1c→sec01 0x24810（`b .`）✓；HardFault 0x3ca1e→0x24812（`mov r0,lr; mov r1,sp; bl 0x23280`）✓；0x3ca29→0x2481c（`b .`）✓；SVC 0x267f0→0xe5e4 ✓；PendSV→0xe684 ✓；SysTick→0xe6e8 ✓。全部吻合。
- ⇒ 載入法：**整包 40MB flat 映像，從 0x17000 起**（本機只載前 0x1E9000 bytes，剛好塞滿 MRAM 2MB 0x17000..0x200000；後面 40MB 的 XIP 還沒處理）。
- 之前 base-0 之所以能跑，是因為 pkg 0x18000 剛好有 [0x1005095c,0x59a5c] 的巧合（= sec01 0x18000 那個 {SP,PC} 小表）。

### 9.2 新模擬：`sim/band8_try16.resc` + `sim/band8_apollo4_try16.repl`

- LoadBinary `/tmp/pkg_prefix.bin`（= full[0:0x1E9000]）→ 0x17000；`[0]=0x10005cf0`、`[4]=0x3ca2d`；cpu Reset
- **必需假造 boot 標記**（firmware 在 0x1E9E8 檢查）：`[0x5dfc0]=0x55667788`、`[0x5dfc4]=0x11223344`（0x3BB40 檢查這對 magic）、`[0x5dfe0]=0x12345678`。不填 → 走「bl 0x1e9d4（設 VTOR/SP/PC 跳走）」r0=0x5e000 → 跳進垃圾 BusFault（那是「另一槽/備援」路徑）。
- 平台 (`try16.repl` = 在 try4 基礎上) 新增：
  - `clkgen_ram: Memory.MappedMemory @ 0x40004000 size 0x800`（**不能 0x1000**：RTC 模型在 0x40004800，重疊會讓 platform 載入卡死）
  - `crypto_ram @ 0x400C0000 size 0x4000`、`xip_flash @ 0x14000000 size 0x2000000`（MSPI0 XIP aperture）
  - `mspi0/1/2: Python.PythonPeripheral @0x40060000/0x40061000/0x40062000 size 0x1000, initable: true`：
    - ⚠️ **狀態要在 `if request.IsInit:` 初始化**（`initable: true`）；若在 script 頂端寫 `regs={}` 每次 access 都會重設！
    - 行為：寫 CTRL(off 0) 且 bit0 START → 清 bit0、設 bit1 STATUS；TXRX(bit7)=0（RX）→ rxcount=1 → 讀 RXENTRIES(0x1C)=rxcount；讀 RXFIFO(0x14) 回 0 並遞減；TXENTRIES(0x18)=0。
  - （原本 pwrctrl stub 仍是 0xffffffff all；0x4FFFF000 stub；gfx stub 0x40090000；ext_sram 0x10160000/0x78000）
- 結果（try16，RunFor 0.2s）：**0 條 missing peripheral 警告**（只剩 2 條 INFO1 OTP 讀 0x42003240 / 0x42003310 = NVM_OTP/INFO1 未 model → 標記 SilenceRange，回 0 可接受）
- 流程：reset 0x3ca2d → memsets → .data copy (0x5bba0→0x10005cf0 len 0x1954) → TCM copy (0x18200→0x10000000 len 0x31f0) → bss → `bl main 0x1EAC0` → 0x1EA78 → 0x1E9E8（marker check）→ **0x1EA02**（正常路徑）→ `bl 0x2031c; 0x2d774; 0x2da14; ...` → CLKGEN(MISC 0x40004044: orr 0xFC0000/0x40) → INFO1 讀 → MSPI0/2 PIO 指令（INSTR=0x0F, ADDR=0xC0 等，輪詢 RXENTRIES，經 TCM wait helper 0x10000F42）→ 寫 XIP flash 0x14200000 起 AA55 pattern（memset 變體 0x2da8c 等）→ ... → 0.2s 時 PC=0x2da8c（填 pattern loop）
- 0.2s 之後（gdb "c" 續跑 / RunFor 2.0）：進入 **NVIC 掃描**：讀 NVIC 位址 0x140..0x17C、0x1C0..、0x240..、0x2C0..、0x300..0x37C、0x380..0x3FC…（= ISER/ICER/ISPR/ICPR/IABR/ITNS 的 word 16..31，即 **IRQ 512..1023**）→ 到 priority(0x400+) 時 **Renode NVIC 模型炸**：
  `IndexOutOfRangeException at NVIC.ExceptionSimpleArray.get_Item → NVIC.HandlePriorityRead`（NVIC.cs：`IRQCount = 512+16+1`，container 只有 ~534；`HandlePriorityRead(offset-PriorityStart)` 的 index = (offset)+16 → 讀到 IRQ≥512 (~offset 0x400+4*129=0x604) 就超界）
  → Renode 整個 process **Abort（core dumped）**。
- 附註：此 NVIC 掃描（IRQ 512..1023）看起來像「firmware 自己在 dump/清 NVIC 全區」或某個 fault handler 的 dump（無法確認是否之前有 fault）。另 nvic 一直有 "MPU RegionNumber / ProcessorFeature" 等 unhandled 讀（不致命）。

### 9.3 下一個 session

1. **繞過/修掉 NVIC crash**（目前唯一硬牆）：
   - (a) 找那段 NVIC 掃描碼、patch firmware 跳過（需 PC：可試 gdb watchpoint `watch *(unsigned int*)0xE000E140`（Renode gdbstub 可能不支援 watchpoint → 試過 "Remote connection closed" 沒停）；或 Renode bus hook (C# `sysbus.AddWatchpointHook`) 不在 monitor 爆炸半徑）。
   - (b) 改 Renode：NVIC.cs `IRQCount = 512+16+1` → 1024+16+1 需重編 Infrastructure.dll（重：dotnet）。或用 `Renode.csproj` 重建。
   - (c) 若這是 fault dump → 找真正的 fault（先查有沒有 HardFault/SVC 觸發）。
2. 接著的目標：跑完 NVIC 掃描 → 之後應該是 OS 起來 / UART log（platform 未接 uart0 輸出，記得 `uart0 CreateFileBackend @/tmp/uart0.txt true`；`uart0` PL011 模型在 0x4001C000）。
3. 40MB 套件後段（sec02+，0x5d700 起）目前只載了 MRAM 範圍內（到 0x200000）；之後若有 XIP/MSPI 讀 flash 需要，把後段映到 0x14000000 或以 MSPI 模型提供。

### 9.4 相關檔案

- `sim/band8_apollo4_try16.repl`（最新平台）、`sim/band8_try16.resc`（RunFor 2.0 → NVIC crash）；`sim/band8_try16gdb.resc`（RunFor 0.2 + gdbstub）
- `/tmp/pkg_prefix.bin` = `head -c 0x1E9000 firmware/m66_1.8.124_full.bin`（每次重開機要用 → 建議腳本化）
- 舊 try7..try15 = 探索過程（try7 第一次 base 0x17000、try8 加 marker、try10 MSPI0、try11 MSPI2、try15/16 XIP flash）


## 10. 2026-12-18: NVIC dump skip → FreeRTOS 起來 → yaffs/NAND 卡點

### 10.1 兩行 byte patch（`sim/band8_try18.resc`）

- `WriteWord 0x3c00c 0x4770`（bx lr）：把 NVIC dump 函式（0x3c00c 起，掃 0xE000E100+4*i 到 i=0x380）直接 return → 不再觸發 Renode NVIC `IndexOutOfRangeException`（IRQ≥512 priority read）。
- `WriteWord 0x26bb8 0x22e0`：`0x26b90` 是 FreeRTOS port.c 的優先權位元數偵測：`movs r2,#0xff` 寫 NVIC IPR0（0xE000E400）讀回 → 真實 Apollo4 是 3 bit（讀回 0xE0 → shift 計數 4）；Renode NVIC IPR 讀回 0xFF → 計數 0xFFFFFFFF → configASSERT port.c:0x1b4。改成寫入 0xE0 → 計數 4 → 過。
- 同函式亦比對 CPUID（0xE000ED00）：port.c 0x18b/0x18c 對 0x410FC271 / 0x410FC270；Renode Cortex-M4F 讀回 0x411FC272 → 不符（branch 跳過，別去改 constant 讓它「相符」，那會直接進 assert）。
- 加上以上兩 patch：0 resets / 0 unhandled exceptions → 一路到 FreeRTOS scheduler。

### 10.2 assert 處理鏈

- `0x3b890` = configASSERT 印「assert failed at <file>:<line>」（字串 0x5aec4/0x5ac24/0x58868；file 0x43ed0=port.c、0x43e48=tasks.c）→ `bl 0x3baec` → [0x10007548+0x18] = 0x3bfe5 → `0x3bfe4` NVIC_SystemReset（AIRCR 0x05FA0004）。
- 0x10007548 vtable：slot1=0x3c00d(dump)、slot2=0x3bcef、…、slot6=0x3bfe5(reset)、…；sec01 內共 5 份 reset 樣板（literal 0x05FA0004 @0x21b70/0x296cc/0x3a228/0x3c008/0x3c680）。

### 10.3 開機流（patch 後）

- Reset_Handler → 0x1eac0 → 0x1ea78 → main `0x1e9e8`（marker check → 0x2031c → flash init → NVIC priority bytes → `bl 0x1ebd0`）
- `0x1ebd0`：xTaskCreate("Setup" 0x43c18，entry 0x1eb54，stack 0x3c00，prio 0xf，param 0x100077a0) → [0x1000779c]=1 → `bl 0x25684` vTaskStartScheduler（建 IDLE entry 0x259f5、0x26394 建 "Tmr Svc"）→ `b 0x1ebf0` 自旋
- Setup `0x1eb54`：`bl 0x2fff8`（yaffs init）→ `bl 0x27a38` → `bl 0x278b8` → `bl 0x3c9a4` → `bl 0x3c9b4` → `bl 0x25708` → `bl 0x274b4`（task_mgr_init：完成會設 [0x1004b1e4]=1，再建 bootloader_task 0x1eb86/0x43bf0、bootloader_display_task 0x1eb98/0x43c00）→ `bl 0x258b8` → `0x27338(1000)` → `0x255a4(0)`（= vTaskDelete(NULL)）→ 函式尾 `add sp,#0xc; pop {r4,r5,pc}`
- 5s/30s RAM 快照：只有 Setup（TCB 0x100192e8, name 0x1001931c）、IDLE（0x10019758）、Tmr Svc（0x10019cc0）；flag [0x1004b1e4]=0 → 從未到 task_mgr_init。

### 10.4 目前卡點：yaffs/NAND 無資料 + 回傳後 reset 圈

- `0x2fff8` → `0x3002a bl 0x39eee("/yaffs2_mount" 0x59864)` → `0x39e2a` → `0x39eba bl 0x34d60`（yaffs guts init）→ `0x34f30 bl 0x379cc` → `0x379d0 bl 0x37248` → `0x3728e bl 0x36f4c` → `0x36f58 bl 0x31372` → `0x31466 bl 0x30f02` → `0x30f3c blx r6`（[r4+0xa0]=0x36151 → `0x36150` readChunkWithTags）→ `blx [r4+0x84]`=0x30379 → `0x2e1fc` → `0x2c5a0` → `0x2eb0c`（NAND 讀）
- `0x2eb0c`：magic [0x1004f6e8]=0xe5a1；`bl 0x2e304`（r1=0x13）、`bl 0x2e484`（r1=0xc0）、`bl 0x228d0`（r3=0x2e2e1 callback）後，在 `0x2ecb0–0x2ecc6` 以 `[sp,#0xb]`（= 0x10005c77）為完成旗標輪詢，上限 0xf423f 次（每圈 `bl 0x24684`→0x43060 thunk）；完成 callback = `0x2e2e0`（`movs r3,#1; strb r3,[r0]; bx lr`）。
- 硬體面：NAND 走 **MSPI2 = 0x40062000**（apollo4b.h MSPI0/1/2_IRQn = 20/21/22）；本平台 mspi0/1/2 是 PythonPeripheral，**沒有 IRQ 輸出**、讀回全 0 → 旗標永不被設 → timeout → 回 error → yaffs 重讀 chunk 0 / 0x40 原地繞。
- 臨時 patch（讓失敗變快）：`WriteDoubleWord 0x2ed34 0x20`、`WriteDoubleWord 0x2ed30 0x20`（0xf423f/0xf4240 → 0x20）→ t48 追蹤：r5 到 0x21 即 exit 0x2ece4 → r4=1 返回。
- 之後：yaffs 失敗 → main 走到尾 `bl 0x255a4`（vTaskDelete(NULL)）→ 返回 → LR=0x26779（`pxPortInitialiseStack` 0x267cc 寫入的初始 LR）→ `0x26778` trampoline 檢查 `[0x10005fcc] == -1`？不等 → `bl 0x3b890`（port.c 行 0x146 assert）→ reset → **整機 reset 圈**（redo Reset_Handler → 重跑全 boot；`gp10.log` 見 `Resetting platform with SYSRESETREQ` ×2）；正常 FreeRTOS 中 vTaskDelete(NULL) 在 `0x25638` 寫 ICSR 0x10000000（PENDSVSET）後應立刻被 PendSV 切走、永不返回。
- 試過直接跳過 `0x2fff8`（`WriteWord 0x2fff8 0x2000; 0x2fffa 0x4770`）→ 26 resets / 104 unhandled → 棄。

### 10.5 下一個 session

1. 主線：yaffs 要真資料（NAND 內容不在 40MB 映像內）→ (a) 做最小 yaffs2 內容；(b) 令 mount/讀取假成功或走無 FS 路徑；(c) 或只求 OS/開機指標。
2. 解 vTaskDelete(NULL) 後 PendSV 為何未在返回前搶佔（BASEPRI/PendSV 優先權/中斷屏蔽），否則永遠撞 trampoline assert → reset。
3. 補 MSPI2/NAND 模型（IRQ 22 → nvic@22；completion 設 flag 0x10005c77）。
4. 參考追蹤工具：`/tmp/blx.py`（Thumb BL 掃描）、`tmp/t36..t52.cmd`。
