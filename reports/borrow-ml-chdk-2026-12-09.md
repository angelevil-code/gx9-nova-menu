# 借 ML / CHDK：GX9「菜单真改相机 · OSD 压制 · 可恢复 · 踩坑」四问答复

> 生成：2026-12-09 · 角色 `ml-study`（纯研究；未改 `port/gx9/**`、`repo/`、`_todo.json`、`CURRENT.md`、桌面卡包）
> 输入：ML 源码（Git 镜像 `dev` 分支）、CHDK 源码（trunk 镜像）、libgphoto2、以及本工作区**只读**核对（`out/gx9_dec/**`、`reports/t147-*`、`reports/external-knowledge.md`）
> 证据标注：**【源】** = 外部源码可指到文件:行；**【测】** = 我在本工作区镜像上跑出来的观测；**【推】** = 我的判断，未上机；**【未找到】** = 我在源码/文档里没找到，不编。

---

## 0. 一页纸

| 问题 | 一句话答复 | 可迁移性 |
|---|---|---|
| **Q1 菜单项怎么真读到/写到相机** | 两家都不是"菜单直接写内存"。ML：`menu_entry.priv` 是**自家变量**，动作函数走 `prop_request_change(属性ID,&值,len)`，由相机 PropMgr 任务异步生效；读回**靠推送**（`PROP_HANDLER` 影子变量），不靠轮询（`_get_prop` 在 ML 里是 `#if 0` 关掉的）。CHDK：`CMenuItem` 绑 `int*`（多半是 `conf` 字段），再由 override 引擎调 `set_property_case(PROPCASE_*)`。**松下确实有等价物**：Lumix 的 **32-bit PTP property**（`0x02000020`=ISO、`0x02000030`=快门、`0x02000040`=光圈…），libgphoto2 已实现 get/set/desc；固件**内部**的同构接口还没定位（见 §1.5 判据 + 负结果）。 | **能（思路）/ 部分（接口）** |
| **Q2 怎么压制相机 OSD** | 两家都**不关硬件平面**：ML 夺 GUI 任务（`TASK_OVERRIDE(gui_main_task)`）、画进 BMP VRAM、双缓冲防闪；要关某个 OSD 元素就**替换 dialog handler 到重定位副本**，把"判底栏"那条 `BL` 改成 `MOV R0,#0`（"no bottom bar displayed"）。CHDK 用独立 GUI 任务画进 bitmap+opacity 覆盖层，**两个 buffer 都写**（固件会翻），OSD 显隐按 `conf` + 相机 `PARAM_DISPLAY_MODE1/2` 判断。**没有找到"关掉相机自带 OSD"的全局开关**。 | **部分能（原则能借，平面开关不能直接借）** |
| **Q3 零闪存与救回** | ML 唯一持久改动是**相机自己的 boot flag**（用官方"固件升级"流程里的 FIR 去拨，不是改代码）+ 卡上扇区写 `EOS_DEVELOP`/`BOOTDISK`；CHDK **完全不动相机**（FAQ 原话 "doesn't make any actual changes"）。两家都**没有**开机看门狗/超时放弃；保证来自"**载荷不在→按原样走**"和"拔卡即恢复"。我们已改闪存 189 B，**回不到零闪存**，但可完整照搬"卡上文件即开关 + fail-open + 成对卸载"的语义。 | **部分能（语义能，路线不能）** |
| **Q4 他们踩过而我们正踩的** | ①钩入口 vs 调用点：ML 明确优先 **改数据/指针**（`TASK_OVERRIDE` 表、`dialog->handler`）→ 其次 **改副本**（reloc 后再 patch）→ 最后才改活代码，且必须校验原字节、可撤销（`patch.c` 的 `E_PATCH_OLD_VALUE_MISMATCH`）。②重入：ML 在属性回调里**绝不等待**（"never wait when called from a property handler (it would lock-up)"），CHDK 把 KBD 与 GUI 拆任务。③cache：ML 有自修改代码必须 flush I-cache 的成文说明，并记录 ARMv7-A/R 上 **cache lockdown 会硬崩**。④UI 反馈：ML 的 `.update` **每次绘制前都跑**、从影子状态取值、改过的项高亮；CHDK 每次改值必置 `gui_menu_redraw`+`gui_set_need_restore()`。 | **能** |

**我建议的第一件事**：不要先找 setter，先做**只读打通 + 诚实显示**——把 24 行的占位值换成"读到的真值/明确的未实现"，并按 ML 的推送模型（`PROP_HANDLER` 式影子）而不是轮询。理由与验收见 §5。

---

## Q1 菜单项如何真正读到 / 写到相机设置

### 1.1 ML：菜单项 → 变量 → `prop_request_change` → PropMgr 任务

**菜单项本体**（`src/menu.h:138-157`）：

```c
struct menu_entry {
    const char * name;
    void * priv;                /* [opt] usually pointer to int32 value */
    int min, max;
    const char** choices;
    menu_select_func select;    /* called on SET/left/right */
    menu_update_func update;    /* called before display */
    ...
};
```

- `priv` 是**ML 自己的变量**（不是相机内存）；`select` 只改这个变量或调功能函数；`update` 在**每次绘制前**把显示串算出来（`menu.c:6852`：`if (entry->update) entry->update(entry, info);`）。
- 所以"菜单项"这一层**根本不碰相机**。真正写相机发生在动作函数里。

**写**（`src/property.c:349`、`:419`）：

```c
void prop_request_change(unsigned property, const void* addr, size_t len);      // 发请求，不等
int  prop_request_change_wait(unsigned property, const void* addr, size_t len, int timeout);
```

实现要点（`:349-417`）：
- 先 `prop_get_prop_len()` 查**已注册 handler 的长度**，`len` 不符就 `ml_assert_handler("PROP_LEN(...) correct:%x called:%x")` + 红屏 + LED 闪；长度 0 直接断言。
- 最后调 Canon 固件桩 `_prop_request_change(property, addr, len)` —— ML 只是**排队请求**，真正生效在相机的 PropMgr 任务里。
- `prop_request_change_wait` 靠 `prop_reset_ack()` + 轮询 `prop_get_ack()`（`:419-441`），**ack 语义 = 下一次属性回调被执行**。

**读**：**推送，不是拉取**。`src/property.h:745` 的 `PROP_HANDLER(id)` 宏把函数注册进 handler 表，运行在 PropMgrTask（宏里带 `REQUIRES(PropMgrTask)`）：

```c
#define PROP_INT(id,name) volatile uint32_t name; \
  PROP_HANDLER(id) { name = buf[0]; }
```

并且 ML **明确废弃了主动读**：`_get_prop()` / `_get_prop_str()` 整段在 `#if 0` 里，注释是 "not reliable in realtime scenarios (race condition?)"（`src/property.c:203-225`）。读长度也改成查 handler 表（`:260-272`）。

**一条完整回路（可以直接当我们的模板）**——`src/shoot.c`：

| 环节 | 位置 | 代码 |
|---|---|---|
| 菜单项 | `shoot.c:3960-3969` | `.name="WBShift G/M", .update=wbs_gm_display, .select=wbs_gm_toggle, .min=-9, .max=9` |
| 显示（读影子） | `shoot.c:2065-2076` | `int gm = lens_info.wbs_gm; MENU_SET_VALUE("%s%d", ...)` |
| 动作（写相机） | `shoot.c:2079-2085` | `prop_request_change(PROP_WBS_GM, &newgm, 4);` |
| 影子更新 | `src/lens.c:1714` | `lens_info.wbs_gm = value;`（在 `PROP_HANDLER` 里） |

**写后回读校验**（不是"发完就算"）：`src/lens.c:2414-2420`

```c
static int prop_set_rawiso(unsigned iso) {
    lens_wait_readytotakepic(64);
    if (iso) iso = COERCE(iso, MIN_ISO, MAX_ISO);
    prop_request_change_wait( PROP_ISO, &iso, 4, 100);
    return lens_info.raw_iso == iso;      // 用影子状态验收
}
```

**属性 ID 表**：`src/property.h`，例如 `PROP_SHUTTER 0x80000005`、`PROP_APERTURE 0x80000006`、`PROP_ISO 0x80000007`、`PROP_WB_MODE_LV 0x80050018`（`:145-149`、`:256`）。ID 是 32 位**不透明句柄**，部分靠猜（源码里就写着 "These are good guesses"）。

**ML 自己写的警告（我们必须读进去）**：
- `src/property.c:1-7` 三行大字：**新移植先关掉 `prop_request_change`**；开启前逐条核对每个调用点的"含义 + 合法范围"是否与成熟机型一致。
- `developer_guide/03_00_architecture.md`：*"Other persistent changes are made indirectly, since DryOS saves various settings ('properties'), and we may alter their content. Saving incorrect properties can make a cam unresponsive until they are reset... try to never have this occur!"* → **写错属性会被相机存进持久设置，可能把相机搞到"必须重置"的状态**。

### 1.2 CHDK：`CMenuItem` 绑 `int*` → override → `set_property_case(PROPCASE_*)`

**菜单项模型**（`core/gui_menu.h:63-80`）：

```c
typedef struct _CMenuItem {
    char  symbol; short type; int text;
    union { int* value;        // pointer to binded variable
            CMenu* sub_menu;
            CMenuItem* state_val_items;
            confColor* conf_colors;
            menu_proc menu_function;
            change_proc change_function; } ;
    union { int arg; ... };
    ...
} CMenuItem;
```

类型是 `MENUITEM_INT/ENUM/BOOL/STATE_VAL_PAIR/PROC/...`（`gui_menu.h:6-16`），`MENUITEM_STATE_VAL_PAIR` 专门表达"开关 + 数值"成对（注释：ISO override 这种）。

**`conf` 是全局配置结构**：`include/conf.h` 里有 `show_osd/hide_osd/osd_color/...`；每个字段用 `CONF_INFO(id, param, type, def)` 登记（`conf.h:593`），`conf.c:865 conf_save()` / `:883 save_config_file()` 落盘到卡上的配置文件。菜单项大量直接绑 `&conf.xxx`。

**相机效果在另一层（override 引擎）**：
- 菜单绑定：`gui.c:1449-1451` `iso_override_items[2] = { INT→&conf.iso_override_value, BOOL→&conf.iso_override_koef }`；`:1491` `MENU_ITEM(..., MENUITEM_STATE_VAL_PAIR, &iso_override_items, 10)`。
- 计算：`core/shooting.c:442 shooting_get_iso_override_value()`。
- 落相机：`core/shooting.c:1928 → shooting_set_iso_real(...)`，底层 `core/shooting.c:496 set_property_case(PROPCASE_ISO_MODE, &vv, sizeof(vv));`，另有 `PROPCASE_SV_MARKET`（`:553`）。

**通用接口**（`include/properties.h:47-54`）——这是 CHDK 的"属性层"全貌：

```c
extern long get_property_case(long id, void *buf, long bufsize);
extern long set_property_case(long id, void *buf, long bufsize);
extern void shooting_set_prop(int id, int v);
extern int  shooting_get_prop(int id);
extern short get_parameter_size(long id);
extern long get_parameter_data(long id, void *buf, long bufsize);
extern long set_parameter_data(long id, void *buf, long bufsize);
```

注意它有**两套 ID 空间**：`PROPCASE_*`（属性）和 `PARAM_*`（UI/参数；CHDK 用它读 `PARAM_DISPLAY_MODE1/2` 判断显示模式，见 Q2）。ID 表按 `CAM_PROPSET` 分版本放 `include/propset1.h … propset13.h`（`properties.h:12-31`），注释写明"每个 propset 对应哪代 DryOS"——**这就是"id→含义"的表，靠逐机型逆向攒出来的**。

### 1.3 松下有没有等价物？

**先说没有的**：
- ML 是 Canon EOS / DryOS 专用（`developer_guide/03_00_architecture.md` 全篇 DryOS/Canon）；
- CHDK 是 Canon PowerShot 专用（`doc/3_faq.txt` 开头："free software ... for many (but not all) Canon PowerShot compact digital cameras"）。
- 两家**都没有 Lumix 移植/研究**。【未找到】任何 ML/CHDK 里的 Panasonic 代码路径。

**再说有的：Lumix 的 32-bit PTP property 就是同构的"属性 ID + get/set"层**（libgphoto2，`camlibs/ptp2/ptp.h`）：

```c
/* Panasonic does not have regular device properties, they use 32bit values */   // ptp.h:3875
#define PTP_DPC_PANASONIC_PhotoStyle          0x02000010
#define PTP_DPC_PANASONIC_ISO                 0x02000020
#define PTP_DPC_PANASONIC_ISO_Param           0x02000021
#define PTP_DPC_PANASONIC_ShutterSpeed        0x02000030
#define PTP_DPC_PANASONIC_ShutterSpeed_Param  0x02000031
#define PTP_DPC_PANASONIC_Aperture            0x02000040
#define PTP_DPC_PANASONIC_Aperture_Param      0x02000041
#define PTP_DPC_PANASONIC_WhiteBalance        0x02000050
#define PTP_DPC_PANASONIC_Exposure            0x02000060
#define PTP_DPC_PANASONIC_AFArea              0x02000070 /* AFCONFIG */
#define PTP_DPC_PANASONIC_CameraMode          0x02000080
```

操作函数（`ptp.h:5485-5489`）：

```c
uint16_t ptp_panasonic_setdeviceproperty    (params, uint32_t propcode, unsigned char *value, uint16_t valuesize);
uint16_t ptp_panasonic_getdeviceproperty    (params, uint32_t propcode, uint16_t *valuesize, uint32_t *currentValue);
uint16_t ptp_panasonic_getdevicepropertydesc(params, uint32_t propcode, uint16_t valuesize,
                                             uint32_t *currentValue, uint32_t **propertyValueList, ...);
```

**`getdevicepropertydesc` 会返回"当前值 + 可选值列表"**——`ptp_config.c:11021-11040` 就是拿它直接生成 gphoto2 的 radio widget；快门的编码规则也写在里面（`_Param` 写毫秒×1000，>1s 加 `0x80000000`，`:11005-11018`）。

这对我们有两层价值：
1. **它是一个现成的"属性读/写/枚举"探针**：插 USB 就能在真机上枚举 GX9 支持哪些 id、当前值、可选值。
2. **它是固件内部实现的"参考实现"**：PTP responder 一定在固件里按 id 分派到某个内部 setter；顺着它就能找到内部通用接口（见判据 ①）。

**本地负结果（省时间用）**：我对 `out/gx9_dec/**` 全部 35 段做了 4 字节对齐扫描，找 `0x02000020/21/30/40/50/60/80`：

- `03_program.bin`：ISO/快门/光圈/白平衡/曝光/AFArea **全 0 命中**；
- `05_postboot1.bin`：`0x02000020` 1 命中；`06_postboot2.bin`：0；
- 只有 `30_rootfs1.bin`（Linux 侧）有 `0x02000020`×4、`0x02000021`×3。

**【测】** 结论：固件**没有**直接拿 PTP 码当内部设置 ID（否则 program 段应出现成片的 id 常量/表）；更可能是 PTP 层做了一次**翻译**。所以"把 PTP 码直接喂给固件内部函数"这条路**不成立**，别先花时间在这上面。

### 1.4 判据：怎么在我们自己的固件里找那个通用接口

按"命中率"排序，前两条是我建议先做的：

1. **从 PTP responder 反推（最高命中率）**。先定位固件里处理 PTP 的函数：搜字符串 `PTP`、`GetDeviceProperty`、`SetDeviceProperty`、`DevicePropDesc`、`MTP`；或从 USB 描述符/端点初始化往上找。PTP 的 GET/SET DeviceProp 分支一定会调用内部"按 id 取值/存值"的函数——**那个被两边共用的 callee 就是通用接口**。判据：同一个函数被 `getdesc`（读范围）、`get`（读值）、`set`（写值）三条路径都调用。
2. **找"大 switch + 统一尾巴"**。特征：一个函数接收 32 位 id，`cmp`/`tbb`/`tbh` 跳转 ≥20 个 case，每个 case 只做"算一个值/取一个指针"然后跳到共同的 store/apply 尾巴。我们已有 capstone/Ghidra 工具链，直接在 program 段扫 `tbb/tbh` 基址表和 `cmp.w #imm` 链即可。
3. **找记录表**。两种常见布局：`{u32 id, u16 len, u16 flags, void* get, void* set}` 或 `{u32 id, u32 offset, u16 type}`。扫"4 字节对齐、同一命名空间、稀疏递增"的 id 串。**注意**：我按 `0x02xxxxxx` 扫已经空了，下一轮要放宽到 `0x8xxxxxxx`、`0x0?xxxxxx`、以及 16 位小枚举。
4. **从相机自己的菜单反推**。在固件 UI 里改 3 个不同设置，各断一次（或静态跟 UI 动作处理函数），取**共同 callee**。与 ① 的结果交叉验证。
5. **反证判据**：如果 3 个设置各自有独立 setter、彼此没有共同分派，那就是"逐项专用 setter"的相机，**别再找通用接口**，直接按项做（成本见表）。

### 1.5 落到"一行菜单项真的改相机"：最小可行路径

| 路线 | 一次性成本 | 每项成本 | 风险 | 何时选 |
|---|---|---|---|---|
| **A. 通用属性接口** | 1–2 周（定位 + 校验 id/长度/范围） | ≈0（加一行表数据） | 写错 id 可能**落盘**（ML 明说会把相机搞到需重置）；长度不符可能崩 | 要做 ≥3 项，或要"读真值" |
| **B. 逐项专用 setter** | 0 | 0.5–2 天/项 | 低（只影响该设置） | 先做 1 项验证链路；或 A 找不到 |

**我的建议：A、B 并行，但顺序是"先读后写"**：

1. **第 1 周只做读**：用 PTP 探针（真机）+ 固件内定位（离线），先把"读到真值"打通；菜单显示改成"真值 / 未实现"两态。这一步**零风险**，且是 ML/CHDK 的共同纪律（显示永远来自影子，不来自占位）。
2. **第 2 周做第一个"写"**：选**瞬时、可见、不落盘、可逆**的一项（ML 的 `PROP_LV_DISPSIZE`（实时取景放大）就属于这一类；GX9 上找同类的"取景显示"设置；**不要**先做会被相机存进 EEPROM 的设置）。严格按 ML 的三段式：`写请求 → 等 ack（下一次属性通知）→ 读回校验 → 失败回滚显示`。
3. **同时**用 1 个 session 追判据 ①（PTP responder → 内部 setter）。追到就切 A，追不到就按 B 逐项做，但代码结构保持"applier 可插拔"，别把 setter 写死在菜单里。

**不要做的事**（ML 血的教训）：不要在没核对长度/范围前批量 `prop_request_change` 式写入；不要把"写请求发出"当成"已生效"；不要让写操作触发相机的"保存设置"路径。

**Q1 最便宜的验证（真机 10 分钟，先于任何固件工作）**：

```bash
gphoto2 --auto-detect
gphoto2 --list-all-config | head -60          # 看 GX9 暴露了哪些属性/选项
gphoto2 --get-config /main/capturesettings/iso
gphoto2 --set-config /main/capturesettings/iso=400   # 只读通后，再试一次写
```

判读：能列出 ISO/快门/光圈且**选项来自相机**（`getdevicepropertydesc` 返回的值表）→ 说明 GX9 的 Lumix 属性层活着，§1.4 判据 ① 的"PTP responder"就有了**可对照的行为基准**；列不出来 → 说明 PTP 通路被裁剪，判据 ① 只能纯静态做。**注意这是待验证项，我们还没插机跑过。**

---

## Q2 如何接管 / 压制相机自己的 UI（OSD）

### 2.1 ML：夺 GUI 任务 + 画进 BMP 平面 + 关单个 OSD 元素

**(a) 夺任务，不夺像素**（`src/gui.c`）：

```c
void ml_gui_main_task() { ... msg_queue_receive(gui_main_struct.msg_queue, &event, 0); ...
    if (handle_buttons(event) == 0) continue;      // 自己的按键处理，返回 0 = 吞掉，Canon 看不到
    ... void(*f)(struct event*) = funcs[index]; f(event);   // 其余按 Canon 函数表原样转发
}
TASK_OVERRIDE( gui_main_task, ml_gui_main_task );          // gui.c:173
```

- ML **替换的是"任务入口指针"**，不是函数入口指令：`TASK_OVERRIDE` 把 `{orig, replacement}` 放进 `.task_overrides` 段（`src/tasks.h:345-351`），`src/init.c:137-150` 在任务创建时比对 entry 再替换。**这是"钩数据不钩代码"的范本**。
- 事件表 `GMT_FUNCTABLE` 原样转发，只在需要时 `return 0` 吞掉——即"**相机 UI 不更新**"是通过"不给它事件"实现的，而不是把它的画擦掉。

**(b) 画在哪**：`src/bmp.c` 开头写明 *"Magic Lantern routines to draw into the BMP LVRAM"*；`src/vram.c` 顶部几何图：**BMP 总 960×540，crop 720×480；LCD 上 BMP 和 LV 通常都是 720×480，1:1**。也就是说 ML 的菜单和相机的 OSD **画在同一块 BMP 平面上**（谁后画谁覆盖），不是"另开一层压上去"。

**(c) 防闪**：`src/menu.c:48-51` `DOUBLE_BUFFERING`（D6+ RGBA 不需要），`:4754-4759`：

```c
if (DOUBLE_BUFFERING) {
    // draw to mirror buffer to avoid flicker
    bmp_draw_to_idle(1);
}
```

**(d) 关掉一个具体的相机 OSD 元素——这是最像我们 `v[8]=0` 的一段**（`src/liveview.c:60-73`）：

```c
// Skip the call to JudgeBottomInfoDispTimerState
// and make it return 0 (i.e. no bottom bar displayed)
*(uint32_t*)(reloc_buf + (uintptr_t)&LiveViewApp_handler_BL_JudgeBottomInfoDispTimerState + offset) = MOV_R0_0_INSTR;
...
if (dialog->handler == (dialog_handler_t) &LiveViewApp_handler)
    dialog->handler = (dialog_handler_t) new_LiveViewAppHandler;   // 换成重定位副本
```

三个要点：**只换 handler 指针**、**只改副本**、**换之前先比对当前 handler**。这就是"让某一元素不出现"的通用做法——**关的是生产者/判定函数，不是显示层**。关掉后相机自己的状态机照跑（它只是不知道底栏被判成"不显示"）。

**(e) 知道相机现在有没有画 OSD**（`src/propvalues.c:316-330`）：

```c
PROP_HANDLER(PROP_LV_OUTPUT_TYPE) {
    /* 1 when Canon overlays are present on the built-in LCD,
       0 when they are not present (so we can display our overlays) */
    lv_disp_mode = (uint8_t)buf[1] & 1;
```

→ ML 不猜，**读相机自己的"overlay 是否存在"状态**，只在没有的时候画自己的 overlay。

**(f) 配色**：ML 的 "Color scheme" 连 Canon 菜单一起改色（`doc/MN-DISPLAY.txt`："including LiveView overlays, Canon menus and ML menus"）——这说明它在**调色板层**也能影响 Canon UI，但不是关。

### 2.2 CHDK：独立 GUI 任务 + bitmap/opacity 覆盖层 + 双写

- **任务拆分**：`include/gui.h:26-40` 注释：*"States for flag to control entering / leaving ALT mode — Set in KBD task code and activated in GUI task - reduces conflicts arising from tasks performing actions that should be done by the other task (e.g. screen erase)"*。即按键处理与绘制分属两个任务，跨任务只传"状态位"。
- **画在哪**：`core/gui_draw.c:30-40` 用 `bitmap_buffer[]` + `opacity_buffer[]` + `active_bitmap_buffer`；有的机型是 RGBA，有的是 YUV（`CAM_DRAW_RGBA` / `CAM_DRAW_YUV`）——**覆盖层带 alpha，是独立层**，天然压在画面之上。
- **画的时候给 Canon UI 让路**：`core/gui_draw.c:278-300 draw_dblpixel_raw()` 的函数注释是 *"Does not overwrite Canon UI"*；实现里先用 opacity 标记判断目标像素是不是"空的"（`0xfdfd` 透明标记 或 `0`）才写 —— 也就是说 CHDK 的覆盖层是**靠 opacity 通道叠上去**的，不是无脑硬盖。这一点对我们有直接启发：我们既然自己合成 720×480，也可以选择"只盖我们自己的区域"。
- **双缓冲教训（很值钱）**：同一段代码在擦除/绘制时同时取 `active_buffer_index` 和 `active_buffer_index^1`：

```c
int active_buffer_index = active_bitmap_buffer & 1;
unsigned short *obu0 = ...opacity_buffer[active_buffer_index]...;
#if !defined(DRAW_ON_ACTIVE_BITMAP_BUFFER_ONLY)
unsigned short *obu1 = ...opacity_buffer[active_buffer_index^1]...;
#endif
```

→ **固件会翻 buffer，只写当前那面 = 花屏**。这与我们的平面翻转是同一类问题。
- **OSD 显隐**：`core/gui_osd.c:981-1025 osd_visible()` —— `conf.show_osd` / `conf.hide_osd`（0=Don't / 1=In Playback / 2=On Disp Press / 3=Both，`:979` 注释）+ 相机自己的显示模式 `get_parameter_data(PARAM_DISPLAY_MODE1/2, ...)`。**注意：这套只管 CHDK 自己的 OSD 显示与否**。
- **"关掉相机自带 OSD"**：**【未找到】** CHDK 里没有全局关相机 OSD 的开关；它靠"画在覆盖层上"而不是"关掉别人"。对会写进 LV 像素的功能（zebra）它用 restore 机制（`gui_set_need_restore()`，`core/gui.c:2382`）。

### 2.3 能不能套到"平面使能"上？

**判断：部分能。能借的是"原则 + 可逆性 + 双缓冲警觉"，不能借的是"他们的具体机关"——因为他们根本没有硬件平面开关，全靠"抢生产者"。**

对照我们的现状（`reports/t147-visibility-applier.md` 已逐字节核过）：
- `0x0407F9AA` 是**分发器**：把调用者栈上 `v[0..10]` 拆成 4 个子记录，`v[4]/v[5]/v[6]` → 三个叠加层模式（`0x05EE5DE4 + out*0x400 + {0x4c,0xac,0x10c}`），`v[7]` → UI 平面模式（`+0x190`），`v[8]` = OSD 平面 enable（`+0x1cc` bit0）。
- 我们的 `v[8]=0` 是**合成器级**开关；ML 的 `JudgeBottomInfoDispTimerState→0` 是**判定函数级**开关。**语义等价**：都是让"某个元素不出现"，都不改状态机。

可以照搬的四条：

1. **成对 install/uninstall**（ML `liveview.c:65-85`：install 前比对 handler，uninstall 时比对新 handler 再换回）。我们的 `v[8]` 门必须在**菜单关闭/异常退出**时恢复，并记录"进门之前的值"，不要写死 1。
2. **读相机自己的意图再决定夺不夺**（ML 的 `lv_disp_mode`）。我们先加一条"当前 OSD 是否该显示"的状态量，只在需要时清零。
3. **每 output 一份，别只关一个**（CHDK 双写教训）。`0x05EE5DE4 + out*0x400` 说明 per-output 各有记录；如果 OSD 平面也是 A/B 两面，**两面都要门**，否则翻面时闪一下相机 UI。
4. **终极做法是门生产者**：如果追到"谁在填 OSD 平面"，就在**生产者入口**用 ML 的方式（指针/表替换、或改重定位副本）门掉，而不是长期占着 `v[8]`。因为长期清 `v[8]` 会让相机的 UI 状态与显示不一致（对焦点框、水平仪都不见了，但相机以为在显示）。

### 2.4 我们的第一步（Q2）

**做"记录式探针"，不改行为**：在 `0x0407F9AA` 的 `v[7]/v[8]` 写入点挂一个**只记录**的钩子，把 `(out, v[7], v[8], LR, 时间)` 写到卡上；跑一次"开机 → 进我们的菜单 → 退出 → 进相机菜单 → 退出"。要回答三个问题：

1. 谁在什么时候把 `v[8]` 置 1/0？是**每个 output 各写一次**，还是只写一个？
2. 我们清掉 `v[8]` 后，相机自己会不会**又把它打开**（周期性 applier）？
3. 退出我们的菜单时，`v[8]` 的"原值"是否每次都一样（能不能安全恢复）？

这决定我们是"门 applier"（便宜、但可能与状态机脱节）还是"门生产者"（贵、但对）。**在拿到这三条数据前，别改 `v[8]` 的现有逻辑。**

---

## Q3 不带刷机的持久化与卸载

### 3.1 ML：相机侧只拨一个"官方支持的 flag"，卡上只写两串 magic

- **相机侧**（唯一持久改动）：ML 用 Canon 自己的"固件升级"流程跑一个 FIR，把 **boot flag** 拨上。`developer_guide/03_00_architecture.md` 原话：*"This is the only direct persistent change we make."* 它**不是代码补丁**，是固件自己管理的开关位。
- **卡侧**：在**文件系统引导扇区**写两串 ASCII（`src/bootflags.c`，FAT16/FAT32/exFAT 各自偏移）：

```
FAT16: 0x2b "EOS_DEVELOP", 0x40 "BOOTDISK"
FAT32: 0x47 "EOS_DEVELOP", 0x5c "BOOTDISK"
exFAT: 130 / 122（并重算 VBR checksum，bootflags.c:74-101 exfat_sum）
```

  同一套逻辑的独立实现见 `tools/card-flags/edit_card_flags.py`（支持 FAT16/32/exFAT，可**移除** flag，注释里还记了 exFAT 在 70D 上的兼容坑）。
- **启动行为矩阵**（架构文档原文）：
  - 没有 boot disk → 正常启动；
  - 有 boot disk 但没有 `autoexec.bin` → **挂起**（故意的错误处理，必须拔电池）；
  - 有 boot disk 且有 `autoexec.bin` → 载入到 `0x800000` 执行。
- **卸载/救回**：格式化卡（magic 消失）；或用 ML 卡的"固件升级"跑 DisableBootDisk（`doc/FAQ.txt:145-150`）；症状与处置写在 `doc/INSTALL.txt:34`、`:211-215`（"屏幕不亮但自动对焦工作"→ 拔电池 + 格式化卡；"不要在可引导卡上放没有 autoexec 的卡"）。

**关键判断**：ML 的"拔卡即恢复"只对**卡可引导**这一半成立；**boot flag 一旦拨上就是持久的**，且"有标志无载荷"会**挂起**——它是 **fail-stop**，不是 fail-safe。

### 3.2 CHDK：零持久改动 + 卡上 loader

- `doc/3_faq.txt` Q3 原话：*"CHDK doesn't make any actual changes to your camera. If you delete the CHDK software from your memory card ... the camera will behave absolutely normally - nothing has been (or ever is) changed, so the warranty is not affected."*
- 卡可引导也是写同样的 flag：`core/gui.c:795-798`：

```c
static void gui_menuproc_mkbootdisk(int arg) {
    mark_filesystem_bootable();     // 声明在 include/sd_card.h
    gui_mbox_init(LANG_INFORMATION, ...);
}
```

- 每机型一个 loader（`loader/<cam>/main.c` + `entry.S`），从卡上被拉起；核心入口在 `platform/<cam>/sub/<fw>/boot.c`。**【未找到】** `mark_filesystem_bootable()` 的实现体（`sd_card.h` 只有声明；大概在平台库，未逐个平台翻）。
- **没有**开机看门狗/超时放弃。【未找到】。

### 3.3 他们怎么保证"变砖可恢复"？

| 机制 | ML | CHDK |
|---|---|---|
| 持久改动 | 只有 boot flag（官方 API 拨） | 无 |
| 载荷移除后 | 卡不可引导 → 正常启动 | 正常启动 |
| 卡可引导 + 载荷缺失 | **挂起**（fail-stop） | 不适用（载荷就是卡） |
| 看门狗/超时 | 无（有运行期 `tskmon`，不是开机恢复） | 无 |
| 文档化救回 | 拔电池 + 格式化卡 / DisableBootDisk | 删卡即恢复 |

**结论**：两家的"可恢复"不是靠 watchdog，而是靠 **(a) 尽量少的持久状态 + (b) 状态与载荷的强绑定**。CHDK 甚至把 (a) 做到 0。

### 3.4 我们能借什么（诚实版：路线借不了，语义全借）

我们已经在闪存里放了 189 B 钩子（`0x0407D030 → 152 B stub → GX9LDR.BIN`），**"零闪存"已经不可能回退**。但他们的语义可以一比一搬：

1. **把"卡上文件"当唯一开关（ML: bootdisk+autoexec / CHDK: 卡即载荷）**。我们的 stub 必须满足：**在任何 patch 之前**先确认 `GX9LDR.BIN` 存在且校验通过；不存在 → **原样跳回原回调**。绝不能复刻 ML 的"有标志无载荷就挂起"。
2. **卡上熔断文件**（我们自创，等价 ML 的 DisableBootDisk 但不用刷机）：loader 第一步查 `GX9LDR.OFF`（或同目录一个固定名），存在就整个绕过。这样"救回"只需要读卡器，不需要相机配合。
3. **成对卸载**：stub 装了什么都记着，退出/异常时恢复；我们只写 RAM，本来就可恢复——**但闪存钩子本身不可撤销，所以钩子必须"零副作用直通"**（不缓存、不改寄存器、不改栈，失败就当没来过）。
4. **把"恢复原 189 B"变成一个演练过的步骤**：我们已经有 `0x5C` 服务读块能力（`reports/gx9-key-runbook.md`），原始字节应当已存档。建议把"读回原字节 → 比对 → 写回 → 冷启动验证"写成卡包 README 的一节并**真做一次**（不是纸面）。
5. **文档措辞照抄 ML**：症状（屏幕不亮/卡死）→ 动作（拔电池、换一张无载荷卡、格式化）→ 期望（原厂行为）。ML 的 INSTALL/FAQ 把这条写得比任何技术文档都清楚，直接借结构。

---

## Q4 他们踩过、而我们正踩的坑

### 4.1 钩函数入口 vs 钩调用点（我们刚被 28 扇入分发器坑过）

ML 的三级优先序，正好对应"我们本可以怎么避免"：

1. **改数据/指针（最安全）**：`TASK_OVERRIDE`（`src/tasks.h:345-351` + `src/init.c:137-150`）——把 `{orig, replacement}` 放段里，任务创建时比对 entry 再换。**不碰任何指令**。
2. **改副本（次安全）**：`src/liveview.c` 把 Canon handler **重定位到自己的 buffer**，在副本上把一条 `BL` 换成 `MOV R0,#0`，然后只替换 `dialog->handler` 指针；替换前还比对 `dialog->handler == &LiveViewApp_handler`。
3. **改活代码（最后手段）**：`src/patch.c` 的 inline hook 明确要求目标处 **≥8 字节**可写（`:241-277`，`mov pc,[pc+4]` + 目标地址），错误码在 `src/patch.h:32-35`（`E_PATCH_ALREADY_PATCHED`/`E_PATCH_OLD_VALUE_MISMATCH`/`E_PATCH_CACHE_COLLISION`…），`patch.c:20-45` 把它们格式化成可读信息；`is_patch_still_applied()` 还能在事后验证补丁还在不在。

**教训**：我们踩的"替换 28 扇入分发器入口 → 冻结/关机"属于**最坏一类**（活代码 + 高扇入 + 多上下文）。可迁移的具体做法：
- 如果那个分发器是通过**函数指针表**被调用的 → 改成替换表项（=ML 第 1 级）；
- 如果必须是代码补丁 → 只改**我们关心的那一个分支的目标**，并在装前校验原字节、装后记录（=ML 第 3 级），不要整体替换入口;
- 任何补丁都要能回答"**谁还会进来**"（扇入 + 中断上下文），ML 的 8 字节要求和 `OLD_VALUE_MISMATCH` 就是为这个存在的。

### 4.2 重入 / 中断上下文 / 栈

**ML**：
- 属性回调有明确的**任务约束**：`PROP_HANDLER` 宏里带 `REQUIRES(PropMgrTask)`（`property.h:748`）。
- **在属性回调里绝不等待**：`prop_request_change_wait` 里显式判断
  ```c
  if (streq(get_current_task_name(), "PropMgr")) {
      /* never wait when called from a property handler (it would lock-up) */
      return 0;
  }
  ```
  （`property.c:425-433`）
- 菜单状态有信号量保护：`menu.c:6849-6863` *"not thread-safe; must be guarded by menu_sem"* + `take_semaphore/give_semaphore`。
- `tskmon.c` 记录**每任务栈用量/剩余**与 **ISR 嵌套**（`:29-37`、`:160-181`、`tskmon_isr_nesting`），是可用的"栈溢出/中断风暴"观测器。

**CHDK**：
- KBD 任务与 GUI 任务分离，跨任务只传状态位（`gui.h:26-40`），注释直接点名冲突场景（"e.g. screen erase"）。
- `action_stack`（`core/action_stack.h`）：需要等待/按键序列的操作排进动作栈，由主循环推进，避免在关键上下文里阻塞。
- `include/asmsafe.h`：从 inline asm 调 C 的寄存器/CPSR 保存宏，注释写明"不要用 naked 函数放 C 代码"。

**迁移到我们**：我们的钩子在 **EGL 交换漏斗**（显示/GPU 上下文，可能被多任务/中断打到）。所以：
- **钩子里只做记录/置标志**，绝不 `msleep`、绝不加锁等相机 ack；
- "写设置 + 等 ack" 挪到**独立任务**（对应 ML 的 PropMgr 教训）；
- 给菜单状态加锁（我们已经有按键掩码，但"菜单状态"和"渲染"跨上下文时仍要）；
- 装一个 ML `tskmon` 式的**栈水位/中断嵌套观测**，比出事后猜便宜得多。

### 4.3 cache 一致性（ARMv7-A / Cortex-A7）

- ML `src/cache_hacks.c:14-47` 把 ARM946 的规则写清楚了：**自修改代码必须 flush i-cache**；写 CP15 寄存器 7 可整体/按行 flush；dcache 复位时自动失效。
- **反例教训**：`cache_hacks.c` 明确写 DIGIC 6+ 是 ARMv7-R/A，*"these cpus ... do not support cache lockdown. Some physical cams have been tested and attempts to use cache lockdown trigger hard crashes"* → **别在 A7 上玩 cache lockdown**。
- 代码来源：`src/arm-mcr.h:114` 起是 ARMv7 的 cache 维护，注释写明 *"from ... chdk ... lib/armutil/cache.c"*（ML 抄 CHDK）。CHDK 侧 `lib/armutil/cache.c` 有 `icache_flush_all()`（`:10`）、`dcache_clean_all()`（`:194`）等。
- ML `patch.c` 把 cache 问题提升为**一等错误码**（`E_PATCH_CACHE_COLLISION`/`E_PATCH_CACHE_ERROR`），补丁前后都管。

**迁移**：我们往 RAM 写 152 B stub 之后，顺序必须是
`clean D-cache(到 PoC) → invalidate I-cache(到 PoU) → DSB → ISB`，**四个核都要 invalidate**（A7 多核；本地 NOVA 上游的工程笔记也是这条，见 `reports/external-knowledge.md` §1.2.1）；另外**别在同一物理地址用两种 cache 属性映射**（同文件已列为"最便宜、最可能解释坏帧"的两件事之一）。

### 4.4 "用户按了没反应"——UI 反馈教训

我们的现状：页 1–5 的 24 行只是改显示，且显示的是占位值（源码注释："the camera keeps the real value, this model does not read it yet"）。

**ML 的做法**：
- 显示永远来自**影子状态**：`.update` 每次绘制前跑（`menu.c:6852`），值从 `lens_info.*` 等影子取（`shoot.c:2065-2076`）。
- **改过的项有视觉标记**：`menu.c:199` `config_var_was_changed(entry->priv)` 参与可见性/高亮判断。
- 动作有反馈：`NotifyBox()` / `beep()`（例如 `shoot.c:2053`、`2061-2062`）。
- 绘制**双缓冲**防闪（`menu.c:4754-4759`）。

**CHDK 的做法**：
- 每次值变化都置重绘标志：`gui_menu.c:603-664` 里 `gui_menu_redraw = 1/2;` 遍布每个 case。
- 需要恢复整屏时 `gui_set_need_restore()`（`core/gui.c:2382`）。
- 值变化回调 `change_callback`（`gui_menu.h`）在改值时执行，用来做"改了就生效"的联动。

**迁移（这是 Q1 的另一半）**：占位值的根因不是"画不出来"，是**没有 readback**。三件套：
1. 每行的 `.update` 从相机读回值（推送影子）——**没有真值就显示"未实现"，不要显示假值**；
2. 写入后进入 `pending`，等 ack 再显示 `已生效`；失败回滚并提示（ML 的 `prop_request_change_wait` + 读回校验就是这个）；
3. 每次改值都要触发一次重绘/反馈（CHDK 的 `gui_menu_redraw`），并修掉"改值态无视觉反馈"。

---

## 5. 按"每周能落地"排序的三件事

### 第 1 周：只读打通 + 诚实显示（零风险，收益最大）

- **做什么**：给 24 行建"影子值"结构；每条能读的读真值，读不到的显式显示 `—（未接）`。菜单绘制从影子取值（ML 的 `.update` 模型），不再存占位串。加 `pending/applied/failed` 三态的最小显示。
- **为什么先做**：这是 ML/CHDK 的共同底座；不做这个，后面每个 setter 都无法验收。且**完全不改相机**。
- **验收**：截屏里不存在"看起来已生效其实没写"的值；进菜单/退出菜单各刷一次不闪；读操作不影响相机行为（拔卡后原厂行为不变）。
- **参考**：`src/menu.h:154-156`、`src/menu.c:6852`、`src/shoot.c:2065-2076`、`core/gui_menu.c:603-664`。

### 第 2 周：一个"瞬时设置"的真写闭环

- **做什么**：选一个**不落盘、可见、可逆**的项（优先实时取景放大/显示类，**避开**会被相机持久化的设置），实现 `写请求 → 等 ack（下一次属性通知）→ 读回校验 → 失败回滚`；同时实测"逐项 setter 成本"（小时数），作为 A/B 路线的判据。
- **为什么第二**：它把"菜单 → 相机"的链路打通一次，产出可复制的模板；同时不冒"写坏持久设置"的险（ML 明说那会把相机搞到需重置）。
- **验收**：改值后**相机自己的 UI 也变**（不只是我们的画面）；退出菜单后状态正确；失败路径能回滚且屏上有提示；记录"这一项花了多少小时"。
- **参考**：`src/property.c:349/419`、`src/lens.c:2414-2420`、`core/shooting.c:496`。

### 第 3 周：OSD 生产的可控门 + 救回演练

- **做什么**：(a) `0x0407F9AA` 记录式探针（不改行为），回答 §2.4 的三个问题；(b) 把 `v[8]` 门做成**成对 install/uninstall** + 记录原值 + 菜单退出必恢复；(c) stub 加"卡上熔断文件"与"载荷缺失直通"；(d) 演练一次"格式化卡 / 恢复原 189 B / 冷启动验证"。
- **为什么第三**：探针数据决定门的层级，先测后改；救回演练是把 Q3 的语义变成**可执行步骤**，成本低但价值极高。
- **验收**：删掉卡上文件开机 = 原厂行为；菜单退出后相机 OSD 恢复；恢复 189 B 的步骤有一次真实成功记录（带日志）。
- **参考**：`src/liveview.c:60-85`、`src/propvalues.c:316-330`、`core/gui_draw.c:236-241`、`src/bootflags.c`、`doc/INSTALL.txt:34/211-215`。

---

## 6. 引用（路径 + URL）

**Magic Lantern**（仓库 `reticulatedpines/magiclantern_simplified`，分支 `dev`；官方是 Mercurial，这是 Git 镜像）
- `src/menu.h`（menu_entry / select / update）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/menu.h#L138
- `src/menu.c`（`entry->update` 调用、`config_var_was_changed`、双缓冲）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/menu.c#L6852 ；#L199 ；#L4754
- `src/property.c`（`prop_request_change`、`prop_request_change_wait`、PropMgr 不等待、`#if 0` 的 `_get_prop`）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/property.c#L349 ；#L419 ；#L203
- `src/property.h`（`PROP_HANDLER` / `PROP_INT`、`PROP_ISO` 等 ID）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/property.h#L745 ；#L145
- `src/shoot.c`（菜单项 → `prop_request_change` 的完整回路）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/shoot.c#L3960 ；#L2079
- `src/lens.c`（写后读回校验；影子更新）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/lens.c#L2414 ；#L1714
- `src/gui.c`（`ml_gui_main_task` / `TASK_OVERRIDE`）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/gui.c#L107
- `src/tasks.h`、`src/init.c`（task_overrides 表与消费）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/tasks.h#L345 ；https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/init.c#L137
- `src/liveview.c`（替换 dialog handler + 把底栏判定改成 `MOV R0,#0`）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/liveview.c#L60
- `src/propvalues.c`（`PROP_LV_OUTPUT_TYPE` → `lv_disp_mode`）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/propvalues.c#L316
- `src/vram.c`（BMP/LV 几何 960×540/720×480）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/vram.c#L14
- `src/bmp.c`（"draw into the BMP LVRAM"）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/bmp.c#L1
- `src/patch.c`（inline hook ≥8 B、错误码、校验）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/patch.c#L20 ；#L241
- `src/cache_hacks.c`（I-cache flush、ARMv7 cache lockdown 硬崩）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/cache_hacks.c#L14
- `src/arm-mcr.h`（ARMv7 cache 维护，注明来自 CHDK）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/arm-mcr.h#L114
- `src/tskmon.c`（栈水位 / ISR 嵌套）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/tskmon.c#L29
- `src/bootflags.c`（卡引导 magic strings / exFAT 校验和；`bootflag_write_bootblock` 在 `:108`）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/src/bootflags.c#L108
- `tools/card-flags/edit_card_flags.py` — https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/tools/card-flags/edit_card_flags.py
- `developer_guide/03_00_architecture.md`（boot flag 是唯一持久改动；属性写错会持久化）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/developer_guide/03_00_architecture.md
- `doc/INSTALL.txt` / `doc/FAQ.txt`（卸载、挂起症状、救回）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/doc/INSTALL.txt ；https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/doc/FAQ.txt
- `doc/MN-DISPLAY.txt`（Color scheme 影响 Canon 菜单）— https://github.com/reticulatedpines/magiclantern_simplified/blob/dev/doc/MN-DISPLAY.txt

**CHDK**（镜像 `ioma8/chdk`，`master`；官方源在 Assembla SVN，行号以此镜像为准）
- `core/gui_menu.h`（`CMenuItem`）— https://github.com/ioma8/chdk/blob/master/core/gui_menu.h#L63
- `core/gui_menu.c`（改值必置 `gui_menu_redraw`）— https://github.com/ioma8/chdk/blob/master/core/gui_menu.c#L603
- `include/conf.h` / `core/conf.c`（`CONF_INFO`、`conf_save`、配置文件）— https://github.com/ioma8/chdk/blob/master/include/conf.h#L593 ；https://github.com/ioma8/chdk/blob/master/core/conf.c#L865
- `include/properties.h`（`get/set_property_case`、`shooting_set_prop`、`get/set_parameter_data`、propset 选择）— https://github.com/ioma8/chdk/blob/master/include/properties.h#L47
- `core/shooting.c`（ISO override → `set_property_case(PROPCASE_ISO_MODE)`；`PROPCASE_*` 语义注释）— https://github.com/ioma8/chdk/blob/master/core/shooting.c#L496 ；#L367
- `core/gui.c`（ISO override 菜单项；`mark_filesystem_bootable`）— https://github.com/ioma8/chdk/blob/master/core/gui.c#L1449 ；#L795
- `core/gui_osd.c`（`osd_visible()` / `hide_osd` / `PARAM_DISPLAY_MODE`）— https://github.com/ioma8/chdk/blob/master/core/gui_osd.c#L979
- `core/gui_draw.c`（bitmap+opacity 覆盖层；**两个 buffer 都写**）— https://github.com/ioma8/chdk/blob/master/core/gui_draw.c#L236
- `include/gui.h`（KBD/GUI 任务分离的理由）— https://github.com/ioma8/chdk/blob/master/include/gui.h#L26
- `core/action_stack.h` / `include/asmsafe.h` — https://github.com/ioma8/chdk/blob/master/core/action_stack.h ；https://github.com/ioma8/chdk/blob/master/include/asmsafe.h
- `lib/armutil/cache.c`（`icache_flush_all` / `dcache_clean_all`）— https://github.com/ioma8/chdk/blob/master/lib/armutil/cache.c#L10
- `include/sd_card.h`（`mark_filesystem_bootable` 声明；实现未定位）— https://github.com/ioma8/chdk/blob/master/include/sd_card.h
- `doc/3_faq.txt`（"doesn't make any actual changes"）— https://github.com/ioma8/chdk/blob/master/doc/3_faq.txt

**libgphoto2**（Lumix 属性层的参考实现）
- `camlibs/ptp2/ptp.h`（"Panasonic ... 32bit values" + `PTP_DPC_PANASONIC_*` + `ptp_panasonic_get/setdeviceproperty*`）— https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/ptp.h#L3875 ；#L5485
- `camlibs/ptp2/config.c`（用 `getdevicepropertydesc` 生成选项；`_Param` 写值）— https://github.com/gphoto/libgphoto2/blob/master/camlibs/ptp2/config.c#L11018 ；#L11029

**本工作区（只读核对）**
- `reports/t147-visibility-applier.md`（`0x0407F9AA` 分发器、`v[4..8]`、per-output 记录、`0x05EE5DE4+…`）
- `reports/external-knowledge.md`（NOVA 上游 cache/flush 经验、CHDK "两个 buffer 都刷"的二手结论）
- `out/gx9_dec/**`（35 段镜像；本文的 PTP 码扫描对象）

---

## 7. 未找到 / 待验证（不许当结论用）

1. **【未找到】** ML / CHDK 任何 Lumix 移植或 Panasonic 研究；两家的通用接口都是 Canon 专有。
2. **【未找到】** ML / CHDK 的"硬件平面使能/层开关"机制。他们是"抢生产者/画覆盖层"，不是"关合成器层"。我们 `v[8]` 的用法在两家源码里没有直接对应物。
3. **【未找到】** 任何开机看门狗/超时自动放弃。ML 是 fail-stop（有标志无载荷就挂起），CHDK 是零持久改动。
4. **【未找到】** CHDK 里"关掉相机自带 OSD"的全局开关；`hide_osd` 只管 CHDK 自己的 OSD。
5. **【未找到】** CHDK `mark_filesystem_bootable()` 的实现体（只找到声明与调用点）。
6. **【待验证】** GX9 真机是否按 libgphoto2 的 `PTP_DPC_PANASONIC_*` 暴露属性、能读能写（USB 插上跑 `gphoto2 --list-all-config` / `--get-config` 即可）。**这是 Q1 最便宜的一步，建议先做**。
7. **【待验证】** 我们固件内部是否存在与 PTP 层同构的"按 id 取值/存值"接口。本文只给了判据和一条**负结果**（program 段没有 PTP 码表），没有定位到函数——不要把这当成"已经找到"。
8. **【待验证】** `0x05EE5DE4 + out*0x400 + 0x1cc` 是否 per-output 双面（A/B），决定 `v[8]` 要不要门两次。需 Q2 的记录式探针回答。
