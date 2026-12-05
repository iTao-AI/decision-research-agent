# 从归还记录到下一班的验证计划

这份 DRA Fieldwork 演示使用虚构的白榆社区工坊。值班负责人起初想优化登记录入。回读现场记录和四条样本后，先把问题改成「排队发生在哪一步」，再留下下一班能执行的测量计划。截图来自实际本地工作台，判断、复算与工作稿均由操作者完成。

![实际工作台：左侧保留两份原始材料，右侧显示已保存的人工交接稿](../../../docs/assets/diagnosis/workspace.png)

## 在浏览器里看演示

静态导览也可离线打开。保留仓库内的文件层级，在浏览器打开本目录的 `index.html`，可展开原始证据、对照人工更正并读交接稿。

1. **核对口径。** [交班观察](shift-notes.txt) 第 2 行区分了到达后等人接手的时间和接手后的登记时间。
2. **回查原表。** [归还计时表](return-times.csv) 有四条记录。前三条的排队时间分别是 8、14、17 分钟，均值为 13 分钟。第四条 B04 没有记时，排队列为空，仍有 5 分钟的登记记录。
3. **更正工作稿。** 将「先考虑缩短收件登记录入」改成「下一班先验证排队发生在哪一步」。B03 里有找空架的观察，其余排队原因仍待核。值班负责人下一班补记到达、接手、登记完成时间，并简记排队原因。[读完整交接稿](handoff.txt)

![实际来源回读：CSV 第 5 行显示 B04 的排队时间缺失，登记时间为 5 分钟](../../../docs/assets/diagnosis/source-readback.png)

另一组受控案例记录了真实模型在补件后如何调整调查重点，以及操作者如何修订原答。[查看真实模型的补件评测](https://github.com/iTao-AI/decision-research-agent/blob/v0.2.1/docs/evidence/fieldwork-diagnosis-release.md)

## 在本机复现

从发布源码或克隆仓库的根目录运行。使用 Python 3.11 与 Node.js `22.22.2+`（22.x）或 `24.15.0+`（24.x）。首次安装依赖通常需要访问包注册表。下面的工作台会话使用回环地址，文本与 CSV 保留在本地状态目录。全程无需模型、研究服务或 MKE 凭据。

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --no-deps -r constraints.txt
npm --prefix frontend ci
npm --prefix frontend run build
PYTHON_DOTENV_DISABLED=1 LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
  python -m fieldwork.web --mode replay --root output/diagnosis-demo --port 7263
```

1. 打开 [现场诊断](http://127.0.0.1:7263/fieldwork/diagnosis)，创建「白榆社区工坊 · 归还登记诊断」。在 **添加材料** 中粘贴 `shift-notes.txt` 的全文，标题为「交班观察」。再通过 **从文件填入** 选取 `return-times.csv`，标题为「归还计时表」。两个文件都选 **新增独立材料**，分别 **保存材料**。
2. 在 **工作稿正文** 输入 `初步假设：先考虑缩短收件登记录入。`，点击 **保存工作稿**。在材料卡选择交班观察的 `p-1` 和计时表的 `row-2` 到 `row-5`，逐项点击 **回读来源**。核对四条记录和两个时间口径，按三个有值样本手算排队均值。
3. 将 **工作稿正文** 改成 [交接稿](handoff.txt) 的内容并保存。展开 **历史工作稿**，可查看先前保存的假设。
4. 关闭页面和服务，用相同的 `--root` 与端口再次启动。打开现场诊断，从 **本地项目** 选回该项目。核对历史稿、交班观察及 `row-5`，点击 **复制工作稿**，粘贴到本地文本编辑器，与交接稿核对。

文本和 CSV 使用 UTF-8，每份最多 96 KiB。CSV 首行为唯一列名，最多 32 列和 200 条数据记录。此示例由本地操作者读表、复算并保存人稿，启动诊断和公开研究功能在该会话中未配置。配置受控诊断、公开研究或本地文本层 PDF，请见 [Fieldwork 操作指南](../../../docs/operations/fieldwork-local.md#start-an-opportunity-diagnosis)。
