# MD 后处理能力盘点与复用建议

> 状态：只读源代码 / 文档审计；不包含代码实现、真实轨迹解析或科研结果。  
> 审计日期：2026-11-29  
> `chem-scitoolkit` 基线：`main @ 87a061b309bbb9fdf4461d2d1d2873dbfd8681fb`

## 1. 结论摘要

**当前 `chem-scitoolkit` 没有从原子坐标轨迹计算 RDF 或 MSD 的能力。** `my_sci_toolkit.md` 只提供 `calculate_diffusion_coefficient(time_ps, msd_angstrom2, ...)`：输入已经算好的 MSD 曲线，再按用户给定的时间区间线性拟合扩散系数。它不读取坐标轨迹、不 unwrap 周期边界、不计算 MSD，也不计算 RDF。

仓库已有的可复用 MD 能力是部分数据接口：
- CP2K `.ener`：读取步数之外的时间、温度、总能量等固定列；当前函数返回 time(ps)、temperature(K)、total energy(Hartree)。
- CP2K `COLVAR`：读取注释行以外的空白分隔数据，但没有解析列名、单位或 CV 定义。
- CP2K 输入生成器：可生成一个基础 NVT MD 输入块；不是后处理器，也没有轨迹读取链。
- `md` 子包：仅导出扩散系数拟合函数。

因此，正确路径是**复用维护中的 MDAnalysis / ASE 等库作为轨迹与分析引擎，把已有 CST 函数用作 MSD 曲线后的扩散拟合**，再由 Data_analysis 管理 operation / Artifact / Analysis Run，由 Pipeline 编排和传递血缘。不要在 CST、Data_analysis、Pipeline 各写一套 RDF/MSD 算法。

## 2. 审计范围和证据基线

本次只读检查了 `main` 基线中的源码、Skill、API Reference、README、示例、测试、依赖元数据，以及 CST 当前两个未合并 PR。源码引用均固定在同一 commit，避免后续分支更新造成口径混淆。

| 文件 | 审计时 SHA | 核查内容 |
|---|---|---|
| `my_sci_toolkit/md/analysis.py` | `f53778191cf5bdb28a831bf09576731c75b614d1` | 当前唯一 MD 分析函数 |
| `my_sci_toolkit/md/__init__.py` | `ec0b12013a1cfab82860abd398072a918983e3ea` | MD 对外导出 |
| `my_sci_toolkit/simulation/cp2k/parser.py` | `f73e0924b747ccc79fac79f3856af7a18f7cf10a` | `.ener`、`COLVAR` 与输出解析 |
| `my_sci_toolkit/simulation/cp2k/colvars.py` | `2d4e06d599e4b8f46c1fbb5a722b70969a62a1bc` | CV 输入块生成 |
| `my_sci_toolkit/simulation/cp2k/builder.py` | `89a6a4c11cd2b012da14fbc9ce81406b6b28a84f` | MD 输入生成 |
| `tests/test_simulation.py` | `59f58c5fb23d9f1d64e32c39109f94f056d2bbc3` | 现有自动化测试范围 |
| `.agents/skills/chem-scitoolkit/SKILL.md` | `153876dbb2b2d03444c30a96c6b0e0526ee80125` | Skill 声明与运行指南 |
| `.agents/skills/chem-scitoolkit/references/api_reference.md` | `58a86c1936a752ce32ed1535b9aa4aa09342d11a` | API 文档覆盖情况 |
| `README.md` | `dbf7b38d3986a1f81e75b939e155cbb7c840189b` | 对外能力描述 |
| `pyproject.toml` | `0c4697f4f6dec591e6de65df0392205bd3b4e57c` | Python 与可选依赖 |

源码基线：[`87a061b309bbb9fdf4461d2d1d2873dbfd8681fb`](https://github.com/Tuzhidingdong/chem-scitoolkit/tree/87a061b309bbb9fdf4461d2d1d2873dbfd8681fb)

## 3. 当前能力逐项核实

| 能力 | 主分支实际状态 | 证据 / 说明 |
|---|---|---|
| RDF (g(r)) | **未实现** | 无 RDF 函数、无 RDF 测试、无实际示例 |
| 从坐标计算 MSD | **未实现** | 无 MSD 计算函数；没有坐标轨迹输入接口 |
| 从已有 MSD 曲线拟合 D | **已实现，范围有限** | `calculate_diffusion_coefficient` |
| CP2K `.ener` 读取 | **部分实现** | 固定列读取，输出三个数组；没有 schema / provenance |
| CP2K `COLVAR` 读取 | **部分实现** | 仅空白表格；没有列语义或单位校验 |
| CP2K position XYZ 轨迹读取 | **未实现** | 没有 trajectory reader |
| CP2K force XYZ 轨迹读取 | **未实现** | 没有 force-vector reader / 单位转换 |
| CP2K CELL 时间序列 | **未实现** | 没有 CELL 输出 parser |
| CP2K restart 读取 | **未实现** | 没有 restart API |
| RDF / MSD 的 Skill runbook | **未实现** | Skill 目录树声称有 RDF/MSD，但无相应 API 或流程 |

### 3.1 已有扩散拟合接口

文件：[`md/analysis.py`](https://github.com/Tuzhidingdong/chem-scitoolkit/blob/87a061b309bbb9fdf4461d2d1d2873dbfd8681fb/my_sci_toolkit/md/analysis.py)

当前签名：

```python
calculate_diffusion_coefficient(
    time_ps,
    msd_angstrom2,
    dim=3,
    fit_range_fraction=(0.2, 0.8),
)
```

真实职责是：
1. 接收已计算的 `time_ps` 和 `msd_angstrom2` 数组；
2. 取默认 20%–80% 区间做一次线性拟合；
3. 依据 Einstein 关系返回 (D)（单位 (10^{-9}\,m^2/s)）和拟合 (R^2)。

它**不判断扩散线性区间是否物理合理**，也不会 unwrap、去漂移、检查帧均匀性、处理多组分原子选择或给出不确定度。默认 `dim=3` 不能直接用于二维 slab 的面内扩散；调用者必须明确维数和拟合区间。当前实现还没有对输入长度、数组形状、非有限值、单调时间或拟合区间有效性作充分校验。

### 3.2 CP2K `.ener` 和 `COLVAR`

文件：[`cp2k/parser.py`](https://github.com/Tuzhidingdong/chem-scitoolkit/blob/87a061b309bbb9fdf4461d2d1d2873dbfd8681fb/my_sci_toolkit/simulation/cp2k/parser.py)

- `read_cp2k_energy_trajectory(path)`：按空格/制表符分列，读取第 2、4、6 列并返回 `time_ps`、`temp_k`、`total_energy_au`。时间列按 fs 除以 1000 转 ps；总能量列以 Hartree 返回。步数、动能、势能、耗时等列被丢弃。
- `read_cp2k_colvar(path)`：以 pandas 读取空白分隔表格，注释行剔除后返回无列名 DataFrame。列的物理意义依赖原始输入文件和 CP2K 输出定义，不应按位置猜测。
- `CP2KParser`：提取最终能量、SCF 收敛标记和 SCF 能量迭代，不是坐标轨迹 parser。

现有两个 reader 没有对应单元测试；本次没有声称它们已通过真实 CP2K 2025.2 文件验收。尤其 `CP2KParser.is_converged()` 会一次性读取整个输出文件，不应拿它处理数百 MB 级日志。Pipeline / Data_analysis 应按需流式扫描必要的片段或复用专用 reader。

### 3.3 CP2K 输入生成和 CV

文件：[`cp2k/builder.py`](https://github.com/Tuzhidingdong/chem-scitoolkit/blob/87a061b309bbb9fdf4461d2d1d2873dbfd8681fb/my_sci_toolkit/simulation/cp2k/builder.py)

`CP2KInputBuilder` 有 `run_type="MD"` 分支，可生成 NVT / CSVR 的基础 `&MOTION &MD` 块。当前这段默认给出 300 K、0.5 fs、20000 steps、20 fs thermostat time constant；这些是现有 builder 行为，不应被误认为通用或适用于任何体系的科学推荐值。

文件：[`cp2k/colvars.py`](https://github.com/Tuzhidingdong/chem-scitoolkit/blob/87a061b309bbb9fdf4461d2d1d2873dbfd8681fb/my_sci_toolkit/simulation/cp2k/colvars.py)

存在 distance / coordination CV 和 metadynamics `&FREE_ENERGY` 输入块生成器；没有读取 HILLS 或解析 CV 时间序列的专门接口。

## 4. 文档、示例、测试与 PR 交叉核对

### 4.1 Skill / API Reference 的不一致

- Skill 的模块树将 `md/` 注释为 “Trajectory RDF, MSD, Diffusion coefficients”；实际只有 D 拟合。
- 当前 Skill 的触发描述没有专门的 CP2K MD trajectory post-processing runbook。
- API Reference 没有记录 `my_sci_toolkit.md` 的 RDF / MSD / diffusion API，也没有 trajectory-reader 部分。
- README 仅列出从 MSD 曲线提取 D 的函数，没有证明 RDF 或 MSD 已实现。

结论：模块树的 RDF / MSD 描述属于**能力声明超前于代码**，需要在对应实现落地后同步修正文档；本审计没有修改 Skill / API / README，以免与 Data_analysis 的实际集成分支重复。

### 4.2 测试 / 示例

- 主分支测试树没有 `tests/test_md.py`。
- `tests/test_simulation.py` 覆盖 CP2K builder、VASP、ORCA、Slurm、旧 Bader 校准；未覆盖 `.ener`、`COLVAR`、diffusion fit、RDF、MSD 或位置 / 力轨迹读取。
- `examples/05_simulation_cp2k_builder.py` 展示的是 CP2K GEO_OPT 输入生成，不是 MD 后处理示例。
- 因此当前没有代码级测试证据可以把 RDF/MSD 列为已实现能力。

### 4.3 CST 现有 PR 状态

审计时下列两个 PR 均为 Draft / Open / 未合并：

| PR | 分支 / HEAD | 本次审计判断 |
|---|---|---|
| [PR #1](https://github.com/Tuzhidingdong/chem-scitoolkit/pull/1) | `dft-finite-cluster-production-interfaces` / `fcdb0405b0336a50bab46947039a700505a2a00a` | 聚焦 finite-system CP2K、DFT output / Bader / PDOS / cube、ASE thermochemistry 与图形接口；没有增加 RDF/MSD 轨迹能力 |
| [PR #2](https://github.com/Tuzhidingdong/chem-scitoolkit/pull/2) | `feat/multiwfn-primary-cp2k-20261129` / `7099b17f4dab597b798ca972e91a624624149108` | 聚焦 Multiwfn 输入生成与电子结构后处理；没有增加 RDF/MSD 轨迹能力 |

PR #2 是单独的后续分支，不代表这些能力已经进入 main。本次报告不修改、重定向或合并上述 PR。

## 5. CP2K MD 文件：现有格式和解析边界

实际数据候选是 UCAS-C1 / Job 172158：CP2K 2025.2、360 原子 slab。此前只读盘点列出了 `M0-1.ener`、`M0-1.restart`、`M0-pos-1.xyz` 和 `M0-frc-1.xyz`。**本审计没有下载或打开这些原始文件；格式与元数据仍由 Local Agent 按 SHA 和实际内容确认。**

CP2K 2025.2 官方输入参考说明：

| 文件类型 | CP2K 2025.2 语义 | 对复用 reader 的影响 |
|---|---|---|
| position trajectory | `MOTION/PRINT/TRAJECTORY` 默认 XMOL / XYZ；原子元素 + x/y/z，坐标单位默认 Å | 通用 XYZ reader 可读坐标，但不能仅凭 XYZ 推断晶胞、PBC 或真实时间 |
| force trajectory | `MOTION/PRINT/FORCES` 可输出 ATOMIC / DCD / XMOL / XYZ；力单位默认 Hartree/Bohr | 不能把力文件当坐标 XYZ；需要专门的 force-vector 解析与显式单位转换 |
| DCD trajectory | DCD 数据含坐标和 cell 信息，但不含元素标签 | 仍需原子顺序一致的 topology / 结构映射 |
| `.ener` | 包含 MD step、time(fs)、kinetic energy(Hartree)、temperature(K)、potential / total energy(Hartree) 等 | 当前 CST reader 只返回其中三列 |
| CELL output | 可单独输出 cell 时间序列，应与 trajectory 使用一致输出间隔 | slab / NPT 或 cell 变化场景需真实 cell 序列，不能拿初始 cell 替代 |
| motion restart | 状态快照，可含 positions、velocities、cell、thermostat / barostat 状态等 | 适合恢复状态或核对单一时间点，不等同于完整轨迹 |

重要的版本边界：**CP2K 2025.2 的 TRAJECTORY / FORCES 文档列出 ATOMIC、DCD、PDB（轨迹）/ XMOL、XYZ 等格式，不列 EXTXYZ。** 较新的 CP2K trunk 文档已加入 EXTXYZ，但不能把新版本功能倒推给已完成的 2025.2 job。ASE 的 Extended XYZ 解析仅适用于文件实际包含其标准化 comment-line / per-atom metadata 的情况。

MDAnalysis 2.11.0 的通用 XYZ reader 有明确限制：坐标按 Å 读取；若未传 `dt`，帧间时间默认 1 ps；cell dimensions 为全零；不把 comment 行中的时间 / cell 信息解析进 Universe；z 后附加列也会被忽略。因此它可以作为**坐标流候选 reader**，但不能不加适配就直接用于本项目的周期性 RDF 或 MSD。若需要 Extended XYZ 中的 lattice / per-frame 参数，先确认 CP2K 输出版本和实际文件格式，再选 ASE reader。

CP2K 官方参考：
- [CP2K 2025.2 TRAJECTORY](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/MOTION/PRINT/TRAJECTORY.html)
- [CP2K 2025.2 FORCES](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/MOTION/PRINT/FORCES.html)
- [CP2K 2025.2 RESTART](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/MOTION/PRINT/RESTART.html)
- [CP2K MD outputs overview](https://github.com/cp2k/cp2k/blob/master/docs/methods/sampling/molecular_dynamics.md)
- [ASE Extended XYZ format](https://ase-lib.org/ase/io/formatoptions.html#extxyz)
- [ASE CP2K DCD / restart readers](https://ase.gitlab.io/ase/_modules/ase/io/cp2k.html)

## 6. 外部分析库与 Skills 评估

### 6.1 建议主选：MDAnalysis

截至审计日期，MDAnalysis 最新稳定版为 2.11.0（2026-10-21），支持 Python 3.11–3.14，并有 Windows x86-64 wheel。

可直接复用的成熟分析接口：
- `MDAnalysis.analysis.rdf.InterRDF`：两组 AtomGroup 的 RDF，最小镜像周期边界处理；结果在 `results.bins` / `results.rdf`。
- `MDAnalysis.analysis.msd.EinsteinMSD`：由轨迹坐标计算 windowed MSD，可指定 xyz / xy / yz / xz / 单轴维度；FFT 路径需要 `tidynamics`。
- `MDAnalysis.transformations.NoJump`：为 MSD 提供周期穿越后的 unwrapped / no-jump 坐标处理。

关键约束：
1. MSD 输入必须是 unwrapped/no-jump 坐标；仅有 wrapped positions 不足以保证正确的长时间 MSD。
2. RDF 需要可靠 box / PBC 信息，AtomGroup selection 与 atom mapping 必须显式。
3. slab 不能盲目使用三维体相密度归一化或 3D MSD；需基于实际晶胞 / 非周期方向定义有效维度。当前 360 原子样本是 slab，面内扩散是否为研究目标必须由 CalculationPlan / 用户任务定义，不能默认。
4. MDA 默认单位是 Å、ps。传入本 CST 扩散拟合 API 时，必须保证 MSD 曲线和时间单位分别转换为 Å²、ps。
5. MDA 的通用 XYZ reader 不保留 CP2K comment-line 中的 timestep / cell；读取成功不等于周期性条件已建立。

MDAnalysis 资源：
- [2.11.0 release and supported Python versions](https://www.mdanalysis.org/2026/10/21/release-2.11.0/)
- [InterRDF API](https://docs.mdanalysis.org/2.11.0/documentation_pages/analysis/rdf.html)
- [EinsteinMSD / NoJump requirements](https://docs.mdanalysis.org/2.11.0/documentation_pages/analysis/msd.html)
- [XYZ reader limitations](https://docs.mdanalysis.org/2.11.0/documentation_pages/coordinates/XYZ.html)
- [Units](https://docs.mdanalysis.org/2.11.0/documentation_pages/units.html)
- 许可证：LGPL-2.1-or-later（应随实际分发方式履行许可证要求）。

**依赖兼容注意**：CST 当前 `pyproject.toml` 声明 Python `>=3.9`，Data_analysis 声明 `>=3.10`；而 MDAnalysis 2.11.0 需要 Python `>=3.11`。不得为了安装最新版而无理由提高全仓库 Python 下限。应将 MD 额外依赖做 Python 版本 marker / 分环境锁定，并在目标 Windows、Linux 环境执行真实导入和读文件验收；如需兼容 Python 3.10，应验证兼容的上一代 MDAnalysis 版本后再固定，而不是凭版本号推断。

### 6.2 专用粒子数组分析候选：freud

`freud-analysis` 3.6.1（2026-09-22）提供：
- `freud.density.RDF`：可显式选择 `exact` / `finite_size` 归一化，对小体系有限尺寸行为更可控；
- `freud.msd.MSD`：window / direct 等模式的 MSD 计算。

但 freud 是位置数组 / box 计算层，不是 CP2K trajectory + topology reader，也不管理 atom identity、Artifact 或 Analysis Run。它适合作为以后经 benchmark 确认后的可选 compute backend，不应作为当前最小依赖或首个集成层。当前 3.6.1 要求 Python >=3.12，许可证 BSD-3-Clause。

资源：
- [freud 3.6.1 PyPI metadata](https://pypi.org/project/freud-analysis/3.6.1/)
- [freud RDF API / normalization modes](https://freud.readthedocs.io/en/v3.6.1/modules/density.html)
- [freud MSD API / window and direct modes](https://freud.readthedocs.io/en/v3.6.1/modules/msd.html)
- [freud v3 migration notes](https://freud.readthedocs.io/en/v3.6.1/gettingstarted/migration.html)

### 6.3 MDTraj

MDTraj 1.11.2（2026-10-05）支持 Python >=3.12，LGPL-2.1-or-later。它有成熟 trajectory / topology 操作，但目前未发现它对本次 CP2K XYZ + cell / force 工作流比 MDA+ASE 更明确的增益。为避免两个高度重叠的 trajectory stack，暂不作为首选依赖；只有在真实样本证明其 reader / 算法有具体优势后再考虑。

资源：[MDTraj 1.11.2 PyPI metadata](https://pypi.org/project/mdtraj/1.11.2/)。

### 6.4 外部 MD Skill

已只读检查 [K-Dense-AI/scientific-agent-skills 的 molecular-dynamics Skill](https://github.com/K-Dense-AI/scientific-agent-skills/tree/c21d13b3cc2894680229ba9959a53281acb9200e/skills/molecular-dynamics)，固定版本来源：
- 仓库 commit：`c21d13b3cc2894680229ba9959a53281acb9200e`
- Skill blob SHA：`e1a81a09291e33467dee3fda41c4581b8db7fe18`
- Skill metadata version `1.3`，last-reviewed `2026-10-01`，MIT。
- 使用 OpenMM + MDAnalysis；重点是蛋白 / 小分子体系的建模和生物物理轨迹分析，覆盖 RMSD / RMSF、contact 等流程。

评估：它可以借鉴 MDAnalysis 版本固定、轨迹单位、topology/selection 检查、NoJump 等分析纪律；**不能直接作为 CP2K slab / 固体 AIMD 的现成 Skill**，也没有替 CST / Data_analysis 提供 RDF/MSD 的 CP2K 文件解析流程。OpenMM 系统准备、蛋白力场、加溶剂等流程与本任务无关，不应搬进来。

建议：由 Data_analysis 负责的 MD 集成分支创建一份窄范围的 `cp2k-md-postprocessing` Skill / runbook，只写真实 CP2K 文件版本识别、reader 选择、cell/PBC/units/atom-order 门禁、MDA RDF/MSD 调用和 provenance 要求；引用而不是整段复制上游蛋白工作流，并保留 MIT attribution。

## 7. 跨仓库职责与当前执行边界

这几个并行任务的职责应保持分离：

### 7.1 Data_analysis：唯一 MD operation / 结果归档层

- [PR #11](https://github.com/Tuzhidingdong/Data_analysis/pull/11) 当前 Draft 分支：`cp2k-dft-artifact-and-evidence-support`，HEAD `1edf2d28ee7d16df02ebceeeaae53d3c43c8cc11`。
- 当前 `registries/operations.json` 中 `md.rdf`、`md.msd` 仍然是 `planned`；PR #11 HEAD 的 operation registry SHA `7df189197ed5c2349e06fde91d02b266b7009510`，这两个条目仍未改为实现。
- 专门实现任务已留在 [PR #11 comment](https://github.com/Tuzhidingdong/Data_analysis/pull/11#issuecomment-7251936412)：从 PR #11 当前 HEAD 建独立 child branch / Draft stacked PR；对接 CST 现有函数并包装 MDAnalysis / ASE；不复制 RDF/MSD 算法。
- 使用现有 `register_inputs()`、`resolve_artifact_path()`、`register_derived_artifact()` 和 Analysis Run schema；所有输入先校验 Artifact ID + SHA，derived output 写入既有 `data/derived`，记录库版本、operation/version、selection、atom mapping、units、time basis、cell/PBC、parameters、warnings 与 limitation。
- 缺少真实单位、topology、PBC / cell、atom selection 时返回明确 blocker；不填默认科研参数。

### 7.2 Pipeline：唯一编排层

- [Pipeline PR #1](https://github.com/Tuzhidingdong/Computation--pipeline/pull/1) 当前 Draft HEAD `5e6e26fdf94efbac54182f819f4879c1aafb1d4d`。
- [专门 MD 编排任务](https://github.com/Tuzhidingdong/Computation--pipeline/pull/1#issuecomment-7251936850) 要求从已注册 Artifact IDs 开始，通过 Data_analysis API 验证 SHA，再调用 Data_analysis 的 dispatcher。Pipeline 只负责 WorkflowStore / Evidence / report 中的血缘传递。
- 不复制 reader、RDF/MSD/Diffusion 算法、绘图和科学解释；无计算、无 HPC 提交、无 CP2K 执行。

### 7.3 Local Agent：真实数据验收层

- 本地验收任务：[Pipeline PR #20 comment](https://github.com/Tuzhidingdong/Computation--pipeline/pull/20#issuecomment-7251937422)。
- 样本固定为 UCAS-C1 / Job 172158，CP2K 2025.2、360 原子 slab，包含 `.ener`、restart、position XYZ、force XYZ。
- 它负责 read-only retrieve、源 SHA 验证、实测格式 / 单位 / frame count / atom order / cell / PBC、安装版本与实际 API smoke；禁止提交新计算 / Slurm、修改源代码、上传原始轨迹到公开仓库。
- `M0.out` 约 369 MB，不应整体读入内存；本次 inventory 未下载或分析原始 HPC 文件。

### 7.4 本仓库 CST：现有功能提供者

本次 Issue #3 仅负责核实“究竟有什么可复用”，不实现 Data_analysis 的 MD adapter，不改 Pipeline，也不运行真实生产计算。CST 继续提供 CP2K parser / input builder / 已有 diffusion-fit API；如将来确需补充基础 reader，应先由 Data_analysis / Local Agent 的实测结果证明缺口，再单独立项，避免重复实现。

## 8. 最小复用方案（建议）

1. **先用 ASE / MDAnalysis 读取器做真实文件兼容性验证**：对 CP2K 2025.2 的实际 `.xyz` / restart / `.ener` / force 数据验证，不做猜测。对位置 XYZ，确认原子数和顺序与真实输入结构一致，并确认能否从输入 / restart / CELL 文件获取 cell。force 文件独立解析，并校验 Hartree/Bohr 等单位。
2. **用 MDAnalysis 做 RDF / MSD**：`InterRDF` / `EinsteinMSD`；MSD 必须先正确 no-jump。优先按现有研究需求显式指定 atom selections、RDF normalization、dimensionality 和时间采样。
3. **用 CST 现有函数拟合 D**：仅当真实 MSD 已成功生成、单位和维度一致、拟合区间有物理依据时，调用 `calculate_diffusion_coefficient`；本次不把其默认 `dim=3` 当成 slab 默认值。
4. **由 Data_analysis 记录并封装结果**：MD operation 只暴露已安装且验证过的能力；原始输入 Artifact、output Artifact、Analysis Run 和 Evidence 全部复用现有 registry/API。
5. **由 Pipeline 编排**：只处理现有 Artifact、operation dispatch、状态、provenance 和报告。
6. **真实数据验收与合成测试分开**：合成 fixture 只验证 contract；UCAS-C1 验收需独立报告 real file hash / reader / cell / PBC / unit / selection 证据。成功读取 / 输出曲线不代表科学收敛或物理解释已经被验证。

## 9. RDF / MSD 前置门禁

任一条件不满足时，operation 应停止并返回 typed blocker，而不是输出看似合理的曲线：

- Source Artifact ID 可解析，文件 SHA 与登记值一致。
- 轨迹 frame count、atom count、atom order 与 topology / source structure 对应。
- 坐标、力、能量、时间单位来自 CP2K 输入设置、header 或受信任的 reader 元数据；禁止只按扩展名推断。
- 明确 simulation time step、输出采样频率、是否存在跳帧 / restart 拼接、time origin。
- cell matrix、周期维度和每帧 cell 是否变化均有证据。slab 需区分面内 periodic 与真空方向。
- 选择的原子 / 组分 / pair groups 有稳定 atom mapping；RDF 的组内 self-pair / molecule exclusions 与 normalization 显式化。
- MSD 输入已 unwrap / no-jump；是否移除整体漂移、使用 2D / 3D / 单轴分量有明确依据。
- 扩散拟合只在已论证的线性区间进行，并报告区间、维度、斜率、拟合统计和 limitations。
- 大轨迹使用 bounded-memory / streaming；不能把数百 MB 级 `.out` 日志一次性全部载入内存。

## 10. 尚未由本次审计解决的事项

以下均由对应执行任务验证，不在本报告中猜测：
- UCAS-C1 四个文件的真实头部、frame 数、实际输出步间隔、坐标和力单位。
- Job 172158 是否有与位置轨迹同频率的 CELL 输出；restart 对应的准确 MD step。
- 现有本地环境实际安装的 ASE / MDAnalysis / tidynamics 版本、reader import origin 和 Windows 行为。
- Data_analysis 新分支实现后的 API contract、真实注册 / resolver / derived-artifact round-trip 和操作输出。
- Pipeline 新分支对 Data_analysis dispatcher 的真实调用、幂等与 Evidence lineage。
- 真实 RDF / MSD / diffusion 的科学适用性与结果；本次没有计算，也没有科学结论。

## 11. 审计声明

- 只读检查 GitHub 源码、PR、Skill、依赖声明和官方文档；本报告不修改任何生产 Python 算法。
- 没有下载、上传、保存或公开 UCAS-C1 原始轨迹 / HPC 文件。
- 没有连接 HPC、执行 CP2K、提交 / 取消 Slurm 作业。
- 没有将 synthetic test、文档能力声明或代码存在等同于真实科研数据验收。
- PR #1 / PR #2 保持原样，均未合并。
