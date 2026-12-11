# navv17 — 取消跨开机崩溃熔断（FUSE），改用「文档 + 纯 RAM 首帧期限」

> 2026-12-09 · 交付目录 `port/gx9/navv17/` · 发布物 `out/GX9LDR_NAVV17.BIN`
> 父版本 navv16（`out/GX9LDR_NAVV16.BIN`，sha256 `95ff1a5f…46f2`，只读输入）
> 判断报告：`reports/navv17-decision.md` · 交付报告：`reports/navv17-2026-12-09.md`

---

## 0. 一句话结论

**取消熔断。** 这块 FAT 没有 `fsync`、没有 `rename`，`fs_open(mode=1)` 会截断整个文件。
navv15 的单槽计数被一次能检测到的写失败毁掉就永久拒绝；navv16 的双槽 + 账本把"永久锁死"
降成"一次空飞"，却又在账本重写上引入新的误锁（掉电丢掉 `0xFFFF` 复活旧失败）。
**在缺少原子原语的文件系统上，任何"跨开机小计数器"都有误锁方向；这个功能唯一独有的价值
只是把"拔卡/删 `GX9LDR.BIN`"自动化。** 代价是三轮修补、两版重做、两次误锁风险，
不划算。

navv17 因此**没有** `A:\GX9BOOT.RUN`、`A:\GX9FAIL.LOG`、`A:\GX9FUSE.RESET`；
`FUSE=` 键仅为旧卡兼容，置 1 只会在日志里打 `fuse=retired`，**不碰任何文件**。
任何 navv16 留下的 `fail=3` 记录 / 账本 / RESET 文件在本版都是死文件（测试里 23 种形状
逐一证明它们既不被打开、也不会导致拒绝）。

替代方案：

1. 卡上 `怎么用.txt` 与桌面指南写清恢复动作：**菜单不出来 → 拔卡，或删/改名
   `GX9LDR.BIN`**。 flashed loader 的 `fs_open("a:\GX9LDR.BIN",2,0)` 失败就尾调用原厂路径
   （`port/gx9/loader_gx9.S:19,54,100`），所以相机不会因为这张卡变砖。
2. 载荷内部保留**纯 RAM 的首帧期限**：装钩后第一次显示回调若在 30 s 或更晚才来，
   恢复全部站点并让这一帧照常走（日志 `late=1`）。它不写任何文件，掉电/复位不会误锁；
   但它**不能穿过一次重启**——RAM 里没有东西能。这一点在文档里明说，不夸大。
3. 不提供跨开机熔断，原因写在报告与卡片文本里，而不是留一个"看起来安全"的半成品。

---

## 1. 与 navv16 的关系

```
navv16（只读输入）                      navv17（本目录）
├─ fuse.c / fuse.h（双槽+账本+RESET） →  删除；cardgate.c/h 只留一个只读 SAFE 检查
├─ navanav.c：FUSE 闸门/ARM/READY     →  删除；只留 SAFE + IDGATE + RAM 首帧期限
├─ log：fuse=/boot=/fail=/stage=/...  →  只留 refuse=（FUSE=1 时多一个 fuse=retired）
├─ plat_gx9.c：-2/-3/-4 错误码         →  原样保留（现在没有被安全决策使用）
└─ 其余（菜单/钩子/页模型/语言包）     →  逐字节相同
```

- navv16 及以下、`repo/`、`_todo.json`、`CURRENT.md`、其他卡包均未改动。
- 9 个已发布 BIN（novahold/novanav 五个 + navv2..navv10）+ navv11..navv16 的 sha256
  在构建前后各校验一次（`build_navv17.sh`）。
- `verify_all.sh` 未改（lead 维护；navv17 的测试由 `build_navv17.sh` 跑）。
- 语言包：`out/NOVALANG_NAVV17.BIN` = navv16 的语言包（75,008 B，`7a5365dd…fc1f`），
  navv17 没有新增界面字符串。

---

## 2. 卡上到底还剩什么

**安全决策相关的跨开机状态：零。**

| 卡文件 | 谁写 | 谁读 | 掉电后果 |
|---|---|---|---|
| `A:\NOVAHOLD.LOG` | 载荷（安装/最终各一次，truncate-write） | **没有任何读取方** | 丢一条日志；不影响任何决策 |
| `A:\NOVAUI.CFG` | 载荷（仅用户显式确认设置时） | `nav_store` 解析器（fail-closed，坏值回默认） | 丢一个设置值；不回拒绝 |
| `A:\GX9SAFE.TXT` | **人** | SAFE 闸门（只读存在性） | 不会自己出现；人删掉即恢复 |
| `A:\GX9BOOT.RUN` 等 navv16 文件 | 本版**不写** | 本版**不读** | 与本版无关；留着/删掉都行 |

`FUSE=0` 是卡包默认。即使旧卡写 `FUSE=1`，也只是日志多一个 `fuse=retired`。
**没有"计数/账本/复位"文件，所以不可能有"计数坏了→误锁"这一类失效。**

---

## 3. 安全边界声明（哪些拦得住 / 拦不住 / 自己坏了怎么办）

### 3.1 拦得住

| 失效 | 本版行为 | 证据 |
|---|---|---|
| 卡上 BIN 损坏/被截断 | `payload_verify` 失败 → `entry` 直接返回 0，一个字节都不写 | 继承 navv6，`navanav.c` 自校验段；sealed trailer 由构建校验 |
| 固件版本/机型/站点不是预期 | IDGATE 拒绝这一飞，`refuse=idgate`，零钩子、零固件写 | `test_navv17_no_fuse.py` D 段 |
| 有人放了 `GX9SAFE.TXT` | SAFE 拒绝，`refuse=safefile`，只读 | 同上 |
| 卡上残留 navv16 `fail=3` / 账本 / RESET | 完全不读；照常装钩 | 23 种损坏形态 × FUSE=0/1，共 46 次真 BIN 飞行 |
| 日志/设置文件写到一半掉电 | 下一次开机照常装钩；日志无人读，设置坏值回默认 | 掉电矩阵：日志 ≥100 个切点 + 设置 45 个切点 |
| 装钩后第一次显示回调迟到 ≥30 s | 恢复 key/OSD/LUT/funnel 站点，让这一帧照常走，`late=1` | deadline 段：29,999 / 30,000 / 30,001 三个边界 |
| 换版本/换卡 | 没有跨卡、跨版本的持久状态；每张卡独立 | 本版不写任何熔断文件 |

### 3.2 拦不住（明说）

- **装钩后确定性崩溃的循环**：如果某次固件写之后相机每飞必崩，navv17 不会在 3 次后
  自动停。恢复动作是人拔卡/删 `GX9LDR.BIN`（见 §4）。
- **载荷/固件 hang 死**：首帧期限只有在"显示回调还会发生"时才有机会执行；CPU 挂死或
  相机复位时 RAM 里什么都不剩。恢复动作是按键/断电/拔电池。
- **第一帧之后才崩**：本版没有任何计数，所以也不存在"第几飞才停"；它不承诺跨开机熔断。
- **闪存里的 flashed loader 本身坏了**：不在这条卡载荷的修复范围内；需要回滚官方固件
  （`reports/recovery.md` §4）。
- **有人故意改卡/改文件**：本版不做防篡改；`GX9SAFE.TXT` 是人工stop，不是安全边界。
- **跨卡预算**：不存在。换卡就是换一份完全独立的配置。

### 3.3 "如果它自己坏了，用户怎么恢复"

| 症状 | 动作 |
|---|---|
| 菜单不出来 / 相机回到原厂界面 | 卡上 `GX9LDR.BIN` 删除或改名 `GX9LDR.OFF`；或直接拔卡开机 |
| 相机在装钩后立刻重启（崩溃循环） | 拔卡 → 开机正常；再用电脑删/改名 `GX9LDR.BIN` |
| 画面卡住、按键无响应 | `Fn2` / `AF-AE LOCK`；或拨电源关机；或拔电池 10 s（RAM 清空） |
| 黑屏、USB 不枚举 | `PLAYBACK + Q.MENU` + 插官方回滚卡（`reports/recovery.md` §2，对方真机验证过） |
| 卡上有 `GX9SAFE.TXT` | 删掉它（这是人放的 stop 文件，不是熔断） |
| 想把 navv16 的熔断文件清掉 | 不需要；navv17 不读它们。想干净就手动删 `GX9BOOT.RUN`/`GX9FAIL.LOG`/`GX9FUSE.RESET*` |

**没有任何卡上文件能让 navv17 因为"计数/账本坏了"而永久拒绝。** 唯一会让它沉默的卡文件
是人自己放的 `GX9SAFE.TXT`；唯一会让它拒绝的固件条件是 IDGATE 的版本/机型/站点不符
（那是保护，不是误锁，换回正确固件即恢复）。

---

## 4. 纯 RAM 首帧期限的精确契约

```
FIRST_FRAME_DEADLINE_MS = 30000

hook_swap() 的入口，在 st.frames++ 之前：
    if (st.armed && st.frames == 0 && (p_ticks() - st.t0) >= 30000) {
        st.late = 1;
        mute_release();  osd_off_disarm(1);  lut3d_hook_release();
        unhook();        /* 恢复 funnel 原字节并置 st.done */
        log_final();     /* 日志 late=1, verdict=HOOKED-THEN-RELEASED, rel=0 */
        return 0;        /* 这一次交换照常发生 */
    }
```

- 它测的是**第一次显示回调**，不是"entry() 里同步 compose 的那一帧"。
- 只在 `armed && frames==0` 时触发；第二次以后的交换不会触发（测试 C 段断言）。
- 触发时**不写 `NOVAUI.CFG`**（没有用户编辑需要保存），只写一次 `NOVAHOLD.LOG`。
- 它不创建任务、不注册定时器、不依赖任何文件；掉电/复位后自然消失。
- 它**不是**"跨开机熔断"，也不被宣传成熔断。

---

## 5. 配置键

| 键 | 默认 | navv17 行为 |
|---|---|---|
| `FUSE` | 0 | 兼容保留；1 只在日志打 `fuse=retired`，零文件 I/O。0/1 的行为完全相同 |
| `SAFE` | 1 | `A:\GX9SAFE.TXT` 存在 → `refuse=safefile why=0x32`，零钩子 |
| `IDGATE` | 1 | 版本字 ∈ {0x0151,0x0154}、机型串、站点原值；不符 → `refuse=idgate why=0x33..0x36` |
| 其余 | 同 navv16 | 逐字节继承；三开关全 0 时日志与 navv14 等价 |

`FUSE=0 SAFE=0 IDGATE=0` 与 navv14 的等价由 `test_navv17_equiv.py` 证明：
4 个场景，帧缓冲逐字节、日志（两处按镜像归一化）、固件补丁字、store audit、卡文件集合全部相同。

---

## 6. 验证

| 套件 | 断言 | 结果 |
|---|---|---|
| `test_navv17_no_fuse.py` | **584** | PASS（46 次真 BIN 损坏形态飞行 + 掉电矩阵 + deadline + SAFE/IDGATE + 静态） |
| `test_navv17_equiv.py` | **78** | PASS（4 场景 vs navv14） |
| `check_navv17.py` | **48** | PASS（静态：无 fuse 模块/路径/写入者；deadline；sealed；写调用普查） |
| 合计 | **710** | 0 失败 |

构建：`sh port/gx9/navv17/build_navv17.sh`（编译/双重链接/密封/静态/三套测试/发布/两张卡）。

---

## 7. 未证

- **真机未跑**：所有结论来自固件字节 + RAM dump + unicorn。navv17 没有真机飞行。
- 30 s 期限的"第一次显示回调迟到"是用 unicorn 的虚拟时钟（`sys_ticks` 由 `dly_tsk` 推进）
  测的；真机上"迟到 30 s"的具体触发场景未测。
- `fs_close` 的耐久性本版**不再关心**：没有任何安全决策依赖一次写是否落盘。日志/设置
  丢了最多丢证据/一个值。这不是"已证明落盘"，是"落不落盘都不改变拒绝/安装的判据"。
- 真机 FAT 的目录项/簇链在掉电下的行为没有测；本版不依赖它做安全决策。

---

## 8. 复现

```sh
cd D:\\deepseek-harness\\default-workspace\\nova-gx9\\port\\gx9\\navv17
sh build_navv17.sh                      # 全链路

# 单跑
python check_navv17.py --elf out/navv17.elf --bin out/navv17.bin \
    --sealed out/navv17.sealed.bin --nm out/navanav.nm.txt
python test_navv17_no_fuse.py --bin out/navv17.sealed.bin
python test_navv17_equiv.py --bin out/navv17.sealed.bin --navv14 ../../../out/GX9LDR_NAVV14.BIN
python mk_cards_navv17.py --force       # 写两张桌面卡
```

---

## 9. 为什么不是"只创建、永不重写"的 ticket 设计

这是任务书允许的另一条路，评估后不采用（详见 `reports/navv17-decision.md` §3）：

1. **SDK 没有目录枚举，也没有 create-if-absent**。`gx9.h` 只有 `fs_open(2,0)` 探测和
   `fs_open(1,1)`（会截断）创建。要数 ticket 只能从 001 起逐个 open 探测；有空洞就数错。
2. **OK 标记也需要序号**；一次 `fs_close` 没落盘（正是未证的那条）就会把已成功的飞次
   误算成失败，**overcount 方向就是误锁**。这与熔断要防的东西相反。
3. **代际清理必须删文件**。题面要求"避免文件数无限增长，同样只创建不修改"，但新建
   `GX9GEN2` 并不会减少旧 ticket；不清就无限增长，清就要 delete，回到被禁止的写目录项。
4. 每次开机在最脆弱的挂载阶段做几十/几百次 `fs_open`，是一个新的 hang/误判面。
5. 它仍然只覆盖 `[装钩, 第一帧)` 这个窄窗口；窗口外（hang、READY 后崩）照样不拦。

结论：**它的复杂度和新失效面，超过它自动化掉的那一次"拔卡/删文件"的价值。**
