<div align="right">
  <strong>简体中文</strong> | <a href="./README.md">English</a>
</div>

# <img src="custom_components/consumable_manager/brand/icon.png" width="64"> 耗材管理器 (Consumable Manager)

[![Release](https://img.shields.io/github/v/release/PraxiGEN/ha_consumable_manager)](https://github.com/PraxiGEN/ha_consumable_manager/releases)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/PraxiGEN/ha_consumable_manager/blob/main/LICENSE)
[![Marketplace](https://img.shields.io/badge/Marketplace-Available-blue.svg)](https://www.hacs.xyz/docs/marketplace/)
[![Home Assistant 2026.1.0 or newer](https://img.shields.io/badge/Home%20Assistant-2026.1.0%2B-41bdf5.svg)](https://www.home-assistant.io/)

**耗材管理器（Consumable Manager）** 不只是库存计数器——它把设备耗材状态监控、库存管理、更换待办、到期提醒通知与自动化服务整合成一套完整的家庭耗材生命周期管理体系。数据全部本地离线计算，不依赖云服务。

## ✨ 核心特性

- 🗂️ **耗材类型监控**：内置电池、净化设备滤芯、加湿器耗材、打印机耗材、扫地机耗材、净水器耗材六类；支持自定义类型向导（类型键、图标、默认阈值一站配齐）。剩余寿命（%）、剩余时间、已使用时长、数值四种阈值类型，大于 / 小于 / 等于三种触发方式，时间单位支持分钟 / 小时 / 天。
- 🔭 **批量绑定与群组**：正则表达式批量匹配或手动多选（取并集），**支持绑定群组（`group.xxx`），成员自动展开监控并动态跟随增减**。
- 🧮 **分组监控**：一个条目内可建多个分组——绑定实体分组（可单独覆盖条目级阈值）与自定义耗材实体（自建倒计时，按已使用时长判定）。每个分组独立生成诊断与数据传感器。
- 📦 **库存管理**：每个耗材一条库存项——名称、关联类型、型号、单位、数量、库存阈值。常用耗材可从内置库下拉一键带出；勾选「更换」待办自动记录更换时间并扣减库存；数量可为负（表示欠货，实体切换警示图标）。
- ✅ **待办联动**：越过阈值自动生成「更换 XX」待办（勾选完成 = 已更换），库存低于阈值自动生成「购买」待办；基于 HA 原生待办平台，支持桌面小组件、日期设置与手动增删。
- 🔔 **通知推送**：实时推送 / 每日定时合并；人性化文案 / 状态值两种样式；HA 系统通知 + notify 通知实体多渠道；支持条目级覆盖渠道、样式、模式与独立定时；边沿触发避免重复轰炸。
- 📚 **双库架构**：内置库随集成分发（中英多语言）；用户库为本地 `config/.consumable_manager/user_library.json`，配置界面与服务均可写入，也支持手工编辑。用户库即贡献草稿，PR 到 `contributions/<你的GitHub用户名>/` 即可由 GitHub Actions 自动验证并组装进内置库。
- 🔌 **自动化服务**：7 个原生服务——绑定实体、解绑实体、查询绑定、添加耗材、添加类型、查询数据、调整库存，配置界面与自动化脚本双入口。
- 🌍 **多语言**：内置库的类型 / 耗材 / 设备名称随 HA 界面语言自动切换，内置中英双语。

## 📦 安装

需要 **Home Assistant 2026.1.0** 或更高版本（为确保品牌图标正确显示，建议 **HA 2026.3+**）。

### 通过市场安装（推荐）

> 自 Home Assistant **2026.11** 起，HACS 已内置为系统自带的 **市场（Marketplace）**，位于 **设置 > 市场**；更早版本请先独立安装 [HACS](https://www.hacs.xyz/)。

[![在 Home Assistant 市场中打开耗材管理器。](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=PraxiGEN&repository=ha_consumable_manager&category=integration)

**或者手动操作：**

1. 打开 Home Assistant，进入 **设置 > 市场**。
2. 搜索 **“耗材管理器”**（或 `Consumable Manager`）。
3. 进入详情页，点击 **安装**。
4. 安装完成后会直接进入配置向导，按提示填写即可使用。

> 安装或更新后仅在 Home Assistant 提示时重启。

## 🔗 更多

- **文档：** [配置与使用指南](md/DOCS_CN.md) | [更新历史](md/CHANGELOG_CN.md) | [耗材库结构与贡献指南](custom_components/consumable_manager/library/README.md)
- **贡献：** 欢迎提交 Issues 或 Pull Requests，参与前请阅读 [CONTRIBUTING.md](https://github.com/PraxiGEN/.github/blob/main/CONTRIBUTING.md)；耗材数据贡献流程见[耗材库贡献指南](custom_components/consumable_manager/library/README.md)。
- **AI 协作：** 在 AI 编码助手协助下完成开发。
- **许可：** [MIT](LICENSE)。

## ⭐ 支持

如果它帮到了您，欢迎点个 Star，也欢迎分享给需要的朋友。
