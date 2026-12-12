# 第三方项目与免责声明

本仓库是 `gx9-nova-menu`（NOVA 的 GX9 移植，作者 `angelevil-code`）。
下面记录我们知道的其他项目，以及**我们与他们没有关系**这件事。

## 我们维护的项目

| 项目 | 说明 |
|---|---|
| **本仓库** `angelevil-code/gx9-nova-menu` | 我们的 GX9 卡上载荷（RAM-only，不写闪存） |
| 上游 `frxncyyy/nova` | NOVA 原项目（GX80/GX85/GX7 II），我们基于它移植 |

## 我们**不维护、不背书**的项目

| 项目 | 关系 | 我们的态度 |
|---|---|---|
| `FuchaZ/gx9-firmware-lab` | **并行队友**：读本项目后在**本仓库的代码树**上并行开发，自己的仓库只放文档/分析与针对本仓库的补丁（`patches/gx9-nova-menu/*.patch`） | **合作者，欢迎合入** |
| `Muyky/gx9-film-test` | 12-10 开源的纯 RAM 注入实现 | 只作参考 |
| `hoangphi01/novax9` | 越南作者的 GX9 固件项目，**源码未全开** | **不推荐安装**（有人试装出过事故） |
| `Mujito123/NAJMAH---Lumix-GX9-mod-inspired-by-NOVA` | 12-10 出现的整合项目：同时打包 novax9 的安装路径、**我们的 loader base `0x00A13000`**、上游 NOVA 的 UI | 见下 |

### 关于 `Mujito123/NAJMAH-GX9`

- 它引用了我们的 `port/gx9/sdk/gx9.h`、`port/gx9/novahold/sites.h`，并使用与本项目相同的 loader base 与 FB 地址；
- 作者自述**只在 Unicorn 里仿真过，从未上机**；
- 它声明 **CC0**，而它打包的 NOVA 是 **MIT + Commons Clause**（Commons Clause 明确禁止售卖，且要求同样的许可条款向下传递）—— 两者不兼容；
- **我们与它没有任何合作、授权或验收关系。任何基于本项目代码或地址表构建的第三方二进制，都不是本项目发布的产物，其风险由发布者承担。**
- 如果你在别处看到"基于 gx9-nova-menu"的包，请先确认：①有没有真机日志 ②许可证是否保留了 Commons Clause ③是不是从本仓库的 releases 下载的。

## 我们的承诺

- 本仓库发布的载荷**只改 RAM**，从不写相机闪存；
- 载荷在任何时候都能退出并回到相机标准状态（见 `reports/` 与卡内说明）；
- 我们不发布、也不推荐任何**未上机验证**的二进制。
