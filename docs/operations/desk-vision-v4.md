# DRA Vision v4 本地预览

此集成分支以 DRA v0.2.1 为基线，在 `/desk` 提供华东履约中心的概念演示。Gemini 原稿的桌面三栏、主视图、访谈回流、改造预演、范围沙盘、决策简报、跨客雷达和新业务入口均可体验。压缩包 SHA-256 为 `d6235081ae69fc13d1c4c123f0f97a9c46d81273138232c74f33adf7f58ab984`。使用仓库已有的 Node 和 Python 依赖。

## 启动

从该分支的仓库根目录运行。已有锁定的 Python 环境时可复用。

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install --no-deps -r constraints.txt
npm --prefix frontend ci
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  .venv/bin/python -m fieldwork.web --mode replay --root output/desk-v4-local --port 7264
```

- [概念演示](http://127.0.0.1:7264/desk) 始终使用虚构案例。交接摘要和 Agent 成果的复制文本带有 Mock 标记。演示操作保存在当前页面内存中，刷新或选择「重置演示」可重新开始。
- [本地证据](http://127.0.0.1:7264/desk?view=local) 通过已有 Diagnosis API 读取本地项目列表、所选项目的材料版本及用户选择的原文锚点。未授权给当前诊断目的地的材料仍可由操作者在本机回读。项目为空或服务读取失败时显示对应状态。
- [业务诊断](http://127.0.0.1:7264/fieldwork/diagnosis) 继续负责材料导入、授权和工作稿。需要回读 PDF 时，按 [Fieldwork 本地运行指南](fieldwork-local.md) 配置本地 MKE，并在该工作台授权本地文本层处理。复用同一 `--root` 可在重启后继续项目。
- [北辰演示](http://127.0.0.1:7264/fieldwork) 和 [决策研究入口](http://127.0.0.1:7264/) 沿用各自的既有运行方式。以上启动命令不需要模型或公开研究凭据。

## 体验与边界

1. 在「华东履约案头」点击「模拟访谈回流」，再进入「改造 To-Be」走完 ORD-106 预演。「范围与商技沙盘」切换需求分期可重算示例金额，二期项同步出现在探索轨。
2. 打开「决策、委派与实绩」，体验预设 Agent 成果、模拟上线实绩和可复制的交付摘要。访问「跨客产品化雷达」或「接手新业务」可体验各自的示例交互。
3. 在「业务诊断」创建测试项目、导入文本或 CSV，再打开「本地证据」。选择该项目、材料版本和锚点并回读。在两个视图间来回切换，虚构案头和本地材料分别显示各自的内容。

立题、搭档回复、访谈回流、需求分期、ROI、Agent 委派、探索轨、上线实绩、MKE 经验模式和跨客立项属于概念演示。真实项目证据页只调用既有的 `GET /api/fieldwork/diagnosis/projects`、项目详情和材料原文接口。材料、版本、授权及诊断稿继续由既有业务诊断工作台管理。

## 检查

```sh
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 .venv/bin/python -m pytest -q tests/test_fieldwork_diagnosis.py
```
