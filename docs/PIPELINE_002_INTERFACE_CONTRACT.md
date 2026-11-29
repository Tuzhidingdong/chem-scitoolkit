# Pipeline 002 Builder / Validator Interface Contract

审计日期：2026-11-30（UTC+8）

本报告依据 GitHub 当前可见源码、PR diff、Actions 结果和仓库文档形成，是 002 向 Pipeline 001 的接口交接，不是 CP2K/Multiwfn 科学验证报告。

## 1. 职责边界与当前结论

| 层 | 负责内容 | 不负责内容 |
|---|---|---|
| Pipeline 001 | Manifest 解析/确认、模型候选与审批、CalculationPlan、全局 DAG、执行控制、调用 002、prepared-input handoff | 不重写 002 已有 Builder/分析算法 |
| Pipeline 002（本仓库） | 可复用结构输入适配、CP2K Builder/Validator、电子结构/振动/热化学和分析工具 | Manifest 生命周期、科学方法审批、全局 DAG、HPC SSH/SCP/Slurm orchestration |
| HPC adapter | SSH/SCP、远端 staging、Slurm 资源和提交执行 | 科学决策与 Artifact 生命周期 |
| Pipeline 003 | Artifact 注册/校验、SHA、解析、QC、Evidence、provenance、归档 | 不代替 001 编排流程或 002 生成 CP2K 输入 |

**供 001 采用的当前接口基线：**

- Repo：Tuzhidingdong/chem-scitoolkit
- Branch：dft-finite-cluster-production-interfaces
- HEAD：fcdb0405b0336a50bab46947039a700505a2a00a
- Builder：my_sci_toolkit.simulation.cp2k.CP2KInputBuilder.build_finite_system
- 输入语法检查：my_sci_toolkit.simulation.cp2k.validate_cp2k_input
- 可执行文件版本探测：validate_cp2k_executable
- 输出任务证据检查：validate_cp2k_output

该 SHA 是代码接口 pin，不代表已通过目标主机的 CP2K、BASIS/POTENTIAL 文件或科学收敛验证。

## 2. PR / HEAD / CI 盘点

| PR | branch / HEAD | 状态 | Hosted CI | 判断 |
|---|---|---|---|---|
| [#1 finite-system Builder](https://github.com/Tuzhidingdong/chem-scitoolkit/pull/1) | dft-finite-cluster-production-interfaces / fcdb0405b0336a50bab46947039a700505a2a00a | Open, Draft, unmerged | [run 46218336418](https://github.com/Tuzhidingdong/chem-scitoolkit/actions/runs/46218336418)，Python 3.10/3.11/3.12 全绿 | 当前推荐 Builder/Validator pin |
| [#2 Multiwfn-first CP2K](https://github.com/Tuzhidingdong/chem-scitoolkit/pull/2) | feat/multiwfn-primary-cp2k-20261129 / 7099b17f4dab597b798ca972e91a624624149108 | Open, Draft, unmerged | [run 46219395153](https://github.com/Tuzhidingdong/chem-scitoolkit/actions/runs/46219395153)，Python 3.10/3.11/3.12 + Windows unit job 全绿 | 可选路径，但尚未与 PR #1 当前 HEAD 同步 |
| [#5 .ener field semantics](https://github.com/Tuzhidingdong/chem-scitoolkit/pull/5) | fix/cp2k-ener-field-semantics-20261129 / 9fdc9d8010b854fd0a79daf912738150d4044f05 | Open, Draft, unmerged | [run 46235954126](https://github.com/Tuzhidingdong/chem-scitoolkit/actions/runs/46235954126)，Python 3.10/3.11/3.12 全绿 | 独立输出解析改进，不是 prepared-input 前置依赖 |

上述 CI 仅证明各提交的 Hosted 单元/合成测试通过。PR #2 的 Multiwfn 调用使用 fake executable 和合成 CP2K AST 输入；Windows job 也是 unit test，不是实装 Multiwfn 菜单验收。PR #5 使用合成 .ener fixture。三个 PR 均未证明真实 CP2K 计算或 Slurm 运行。

### PR #2 与 PR #1 当前 HEAD 的分支差异

PR #2 的 base SHA 为 dc1290a6c58aa9291b1b5d28503ac9a95ffbc4ba。比较 PR #1 当前 HEAD fcdb040... 与 PR #2 HEAD 7099b17...，GitHub compare 返回 **diverged**，共同祖先为 dcd6231edb776062a8899c2015408f5cb9ce92f0；PR #2 一侧相对共同祖先有 8 个提交，PR #1 当前 HEAD 一侧有 2 个提交。变化有重叠，涉及：

- my_sci_toolkit/simulation/cp2k/builder.py
- my_sci_toolkit/simulation/cp2k/dft_workflows.py
- my_sci_toolkit/simulation/cp2k/__init__.py
- tests/test_dft_workflows.py、tests/test_pdos_wrapper.py
- Skill/API reference、README、CI workflow

因此 PR #2 自身 CI 绿灯不等于它已在 PR #1 当前接口上集成通过。应由 PR 作者在独立分支同步至 fcdb040...、解决重叠并重新运行完整 CI。本轮未改写 PR #2 历史。

## 3. PR #1 Builder 实际输入契约

源码：my_sci_toolkit/simulation/cp2k/builder.py，PR #1 HEAD fcdb040...，blob SHA 172012b952455dcf4011dcde84129cc128d66e17。

方法签名：

    CP2KInputBuilder.build_finite_system(
        atoms, cell, *,
        kind_definitions,
        total_charge=None, multiplicity=None, uks=None,
        cell_periodicity="NONE", poisson_periodicity="NONE",
        poisson_solver="MT", center_coordinates=False,
        basis_file_name="BASIS_MOLOPT",
        potential_file_name="GTH_POTENTIALS",
        xc_functional=None, dispersion_model=None,
        dispersion_reference_functional=None,
        dispersion_parameter_file=None,
        cutoff_ry=None, rel_cutoff_ry=None, run_type=None,
        scf_method="OT", eps_scf=1.0e-6, max_scf=100,
        smearing=None, added_mos=None, mixing=None,
        print_sections=None,
    ) -> str

### 输入字段与约束

- atoms：非空、有序序列，每项 (kind_label, x, y, z)。首字段是 CP2K KIND 标签，不保证等同于元素符号；同一元素可使用不同 KIND 标签区分基组/赝势。坐标须为有限数值。
- cell：须提供正且有限的 a/b/c，以及有效的 alpha/beta/gamma。CP2K CELL/COORD 默认长度单位为 Å，角度为 degree；若上游数据使用其他单位，必须先显式换算。参考：[CP2K CELL](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/SUBSYS/CELL.html)、[CP2K COORD](https://manual.cp2k.org/cp2k-2025_2-branch/CP2K_INPUT/FORCE_EVAL/SUBSYS/COORD.html)。
- kind_definitions：键集合必须与 atoms 实际出现的 KIND 标签集合完全一致。每个 KIND 至少含 element、basis_set、potential；要做电子数/自旋奇偶性检查，还需可信的 valence_electrons。
- total_charge、multiplicity、uks：必须由已批准、冻结的 CalculationPlan 提供，不要依赖默认值。当前 multiplicity > 1 要求 UKS；当所有 KIND 均提供 valence-electron metadata 时，Builder 检查净电子数整数性和 multiplicity 奇偶性。闭壳层缺少 valence metadata 时会跳过电子数校验，并非证明输入正确。
- cell_periodicity / poisson_periodicity / poisson_solver：有限体系须显式使用批准的组合。当前 cell PERIODIC NONE 要求 Poisson PERIODIC NONE；solver 支持 MT/WAVELET/ANALYTIC。MT cell-size 安全裕量需要上游科学方案提供，Builder 不自动计算 cluster 与 cell 的最小间距。
- xc_functional、dispersion、cutoff、SCF、smearing/mixing、added MOs 和 print sections：由 CalculationPlan 提供。类仍保留兼容性默认值（例如 XC/cutoff/rel_cutoff），因此“未传参”不能解释为科学审批完成。

### 返回与副作用

- build_finite_system() 返回完整 CP2K 输入文本 str；本身不写文件、不注册 Artifact、不创建 Project Run。
- 001 应把文本写入自己的 prepared-input 路径，再调用 003/Artifact 层登记并计算 SHA。
- BaseInputBuilder.write() 调用的是旧 build(**kwargs) / CIF 流程，不会自动调用 build_finite_system()。不能误把 builder.write(...) 当作此新接口的文件输出入口。
- 旧 build_from_structure() / build_cp2k_from_cif() 不能视为具备相同显式 KIND 和有限体系边界的新 Builder 替代品。

## 4. 验证必须分层

不得把语法 lint、文件校验、CP2K 版本探测和真实计算统一压成一个 validated 布尔值。

### L0 — 输入生成

build_finite_system() 返回输入文本。调用方保存 CalculationPlan 字段、ordered KIND/atom mapping、工具 commit 和输出文件 SHA。该层仅表示“生成”，不表示语法或科学正确。

### L1 — CP2K 输入语法 lint

validate_cp2k_input(input_path, base_dir=None) 调用 cp2klint，返回 status、return code、command、stdout、stderr。输入文件不存在或未安装 cp2klint 会抛出 FileNotFoundError；子进程非零返回码返回 status="failed"。

**L1 不等同于 BASIS/POTENTIAL 数据文件校验。** cp2klint 检查输入语法；--base-dir 用于相对 @include 搜索。cp2k-input-tools 把 BASIS/POTENTIAL 数据文件检查另列为 cp2k-datafile-lint。当前 wrapper 仅调用 cp2klint，不调用 datafile linter，也不验证 BASIS/POTENTIAL 文件存在性、SHA 或 KIND 条目兼容性。参考：[cp2k-input-tools CLI](https://cp2k-input-tools.readthedocs.io/en/latest/cli.html)。

### L2 — BASIS/POTENTIAL 数据文件验证（当前能力缺口）

当前 Builder 只把全局 basis_file_name / potential_file_name 和 KIND 的 basis_set / potential 字符串写入输入文件；它不解析搜索路径、不打开文件、不计算 SHA，也不证明 KIND 条目存在或兼容目标 CP2K 版本。

L2 要通过，至少独立保存：
1. 数据文件的实际解析路径、存在性和可读性；
2. 文件大小及 SHA-256；
3. 每个 KIND 的 basis/potential 标识与文件中实际条目的匹配结果；
4. 数据文件来源/版本，以及与目标 CP2K 发行版兼容性的证据。

cp2k-datafile-lint 可做数据文件格式检查，但仍不能代替目标 CP2K 二进制接受完整输入。L2 尚不是本库已完成能力。

### L3 — CP2K 可执行文件版本探测

validate_cp2k_executable(executable=None) 仅运行候选二进制的 --version，记录路径、版本文本和 return code。它不读取待运行输入、不检查目标环境数据文件、不执行输入文件，也没有 expected_version 参数。001 必须自行对照计划版本；status="passed" 仅表示 version probe 成功。

### L4 — 真实 CP2K 输出任务证据

validate_cp2k_output(log_path, run_type) 解析已有 CP2K log，支持 ENERGY、ENERGY_FORCE、GEO_OPT：

- ENERGY：正常结束、SCF 收敛、最终 QS energy、无 fatal error；
- ENERGY_FORCE：在上述基础上要求原子力记录；
- GEO_OPT：还要求优化完成标志，并在最后一个 force block 后有 maximum force 和 RMS force 指标。

返回 task、状态、termination/SCF/task evidence、final energy、fatal errors、warnings、CP2K version 和 parser version。它不启动计算、不检查 Slurm 状态，也不自动把 log 与输入 Artifact SHA 绑定。001/003 必须通过 Run/Artifact provenance 关联输入、输出和 validator 报告。

## 5. 001 调用示例

以下只展示现有接口形状。所有 plan 字段都必须来自已批准并冻结的 CalculationPlan；atoms、cell、kind_definitions 必须来自有来源记录的结构结果。

    from pathlib import Path
    from my_sci_toolkit.simulation.cp2k import (
        CP2KInputBuilder,
        validate_cp2k_input,
    )

    builder = CP2KInputBuilder(
        project_name=plan.project_name,
        run_type=plan.run_type,
        functional=plan.xc_functional,
        cutoff_ry=plan.cutoff_ry,
        rel_cutoff_ry=plan.rel_cutoff_ry,
    )

    input_text = builder.build_finite_system(
        atoms=atoms,  # ordered tuples: (kind_label, x, y, z)
        cell=cell,
        kind_definitions=kind_definitions,
        total_charge=plan.total_charge,
        multiplicity=plan.multiplicity,
        uks=plan.uks,
        cell_periodicity=plan.cell_periodicity,
        poisson_periodicity=plan.poisson_periodicity,
        poisson_solver=plan.poisson_solver,
        basis_file_name=plan.basis_file_name,
        potential_file_name=plan.potential_file_name,
        xc_functional=plan.xc_functional,
        dispersion_model=plan.dispersion_model,
        dispersion_reference_functional=plan.dispersion_reference_functional,
        dispersion_parameter_file=plan.dispersion_parameter_file,
        cutoff_ry=plan.cutoff_ry,
        rel_cutoff_ry=plan.rel_cutoff_ry,
        run_type=plan.run_type,
        scf_method=plan.scf_method,
        eps_scf=plan.eps_scf,
        max_scf=plan.max_scf,
        smearing=plan.smearing,
        mixing=plan.mixing,
        added_mos=plan.added_mos,
        print_sections=plan.print_sections,
    )

    input_path = Path(prepared_input_path)
    input_path.parent.mkdir(parents=True, exist_ok=True)
    input_path.write_text(input_text, encoding="utf-8", newline="\n")

    try:
        lint = validate_cp2k_input(input_path, base_dir=input_path.parent)
    except FileNotFoundError as exc:
        raise RuntimeError(f"CP2K syntax lint unavailable: {exc}") from exc

    if lint["status"] != "passed":
        raise RuntimeError(f"CP2K syntax lint failed: {lint}")

    # 由 001/003 注册 Artifact 并保留 provenance；本阶段不自动提交 HPC。

L1 通过不得直接写成 VALIDATED_FOR_SCOPE。

## 6. 001/003 建议持久化契约

现有 002 API 尚未统一成 typed request/result schema：Builder 返回字符串，Validator 返回 dict，部分工具缺失场景抛出异常。建议 001 做薄 adapter 与结构化持久化，不要复制 Builder 算法。

每次 prepared-input 至少记录：

| 字段 | 内容 |
|---|---|
| provider | chem-scitoolkit |
| provider_commit | 精确 40 位 commit SHA（当前 pin fcdb040...） |
| provider_api | 完整 Builder / Validator 模块与函数名 |
| request_sha256 | 冻结 CalculationPlan + 结构输入 + KIND 定义的规范化摘要 |
| input_artifact | 路径/Artifact ID、字节数、SHA-256 |
| structure_provenance | 来源 Artifact、ordered atoms、元素/KIND 映射、cell、坐标单位、生成工具/版本 |
| dft_configuration | charge、multiplicity、UKS、periodicity/Poisson、XC、dispersion、cutoff、SCF、逐 KIND BASIS/POTENTIAL |
| datafiles | BASIS/POTENTIAL 实际路径、SHA、版本、条目匹配结果；L2 完成前必须明确标成 missing/unverified |
| validation | 分开的 L1/L2/L3/L4 状态、validator 版本、命令、return code、stdout/stderr、诊断 |
| timestamps | prepare 与每项验证的时间戳 |
| status | 由 001 根据证据推导，不由单个 002 函数声称最终科学有效 |

建议 001 adapter 保留原始异常类、message、脱敏后的 context/stack 和发生阶段；可映射为 INPUT_INVALID、PARAMETER_NOT_CONFIGURED、TOOL_UNAVAILABLE、LINT_FAILED、DATAFILE_UNVERIFIED、VERSION_MISMATCH、OUTPUT_INVALID、EXECUTION_INCOMPLETE。这些是集成建议，不是当前库已经实现的异常枚举。

推荐状态：
- BUILT：文件已生成，SHA 已记录；
- SYNTAX_LINTED：L1 通过；
- DATA_FILES_VERIFIED：L2 路径、SHA、KIND 条目匹配通过；
- EXECUTABLE_IDENTIFIED：目标环境 CP2K 路径/版本已记录且符合计划；
- RUNTIME_VALIDATED：与输入 SHA 绑定的真实 CP2K 运行存在，L4 按任务通过；
- VALIDATED_FOR_SCOPE：上述证据齐全，逐 KIND BASIS/POTENTIAL、CP2K 版本、输入/输出 SHA、真实运行/收敛结果均匹配本次体系和任务 scope。

上述状态属于 001/003 集成契约，不是 002 当前返回值。任一层缺证据均停留在较低状态并输出 blocker。Scheduler COMPLETED、lint passed、AST parse passed、文件名存在或单元测试全绿，都不能单独升级到 VALIDATED_FOR_SCOPE。

## 7. PR #2 Multiwfn 路径判断

PR #2 新增 generate_cp2k_input_multiwfn(cif_path, output_inp, *, calculation_config, kind_definitions, menu_commands, atom_kind_labels=None, multiwfn_path=None, timeout_sec=300, overwrite=False)。

流程是 Multiwfn 先生成 raw input，再由可选 cp2k-input-tools AST 写入明确配置，并重解析 final AST。要求调用方提供精确版本对应的 menu_commands，无静默 fallback。provenance 记录 CIF、raw input、final input 和 run record 的 SHA。

**SUCCESS 语义：** 仅表示 Multiwfn 输入生成 + AST 修改/重解析通过；明确不启动 CP2K。target_cp2k_version 仅被记录，不等于真实二进制版本匹配。每 KIND 的 BASIS/POTENTIAL 仍作为配置字符串写入，不负责读取文件或校验 SHA。

建议先将 PR #1 当前 HEAD 作为 001 主链 Builder pin。PR #2 暂作可选 provider；其分支必须先同步至 fcdb040...、解决重叠、重跑 CI，并完成目标版本真实 Multiwfn 菜单验收，再考虑集成。不要自动 fallback 或混用两条路径。

## 8. PR #5 .ener parser 兼容性

PR #5 新增 read_cp2k_energy_file()，返回命名字段：step、time_fs、kinetic_energy_au、temperature_k、potential_energy_au、conserved_quantity_au、used_time_s。旧 read_cp2k_energy_trajectory() 保持原三数组顺序/数值；第三数组仍对应第六列 Cons Qty[a.u.]，并非所有 ensemble 下都可解释为体系物理总能量。PR #5 与 prepare-input 没有直接耦合，不构成 001 主链阻断依赖。

## 9. 结构 / 团簇 / ASE / ACAT 公共接口判断

当前 main 的 my_sci_toolkit.structure 主要提供 calculate_d_spacing 等晶体学能力；代码搜索未发现 ACAT adapter 或通用团簇生成公共 API。PR #1 Builder 输入已经是有序 KIND/坐标和 cell，不负责结构选择或生成。

最小策略：
1. 暂不大规模搬迁目录，不为统一目录而重写结构代码。
2. 001 负责结构候选选择、审批和 Artifact lineage；结构生成由批准的上游工具完成。
3. 若确认 ASE/ACAT 需要成为 002 公共能力，再做薄的 optional adapter：输入明确结构/参数，输出 ordered atoms + cell + 元素/KIND 映射 + provenance，不复制 ASE/ACAT 算法。
4. 在 API、跨体系测试与版本策略齐备前，不标成“可直接调用”。

## 10. 待补齐 / 风险

1. **L2 BASIS/POTENTIAL 校验未实现：** 无独立文件解析、SHA、逐 KIND 条目匹配和 CP2K 版本兼容报告。
2. **L3 缺少 expected version 比较：** validate_cp2k_executable 仅探测版本，001 需外部比对。
3. **Builder 数值类型边界：** 部分整数使用 int() 转换，浮点 charge/multiplicity/计数可能被截断；001 Plan schema 应先拒绝非整数。部分文本 token 也未统一做单行校验。
4. **电子数检查不总是执行：** 只有所有 KIND 均提供 valence metadata 才计算奇偶性；闭壳层缺 metadata 时会跳过。
5. **linter 进程健壮性：** validate_cp2k_input 无显式 timeout，subprocess 启动 OSError 未统一结构化；调用方需捕获。
6. **输出 provenance：** validate_cp2k_output 不确认 log 与输入/datafile SHA 对应，需 001/003 通过 Run/Artifact 建立关系。
7. **PR #2 分支不同步：** 同步至当前 PR #1 HEAD 并重跑 CI 前，不要作为已集成依赖。
8. **DFT profile 保守语义：** 缺目标 CP2K 版本、逐 KIND BASIS/POTENTIAL 实际证据、数据文件 SHA、真实任务输出/收敛证据时，不得标记 VALIDATED_FOR_SCOPE。

## 11. 本次未执行

- 未运行真实 CP2K 输入或 DFT 计算；
- 未运行真实 Multiwfn 二进制或验收版本特定 menu；
- 未访问用户 Windows 环境或 BASIS/POTENTIAL 安装目录；
- 未连接 HPC、未进行远端 staging、未提交 Slurm；
- 未修改 main、未合并 PR #1/#2/#5、未改写既有分支历史。

## 12. Hosted CI 复现依据

- PR #1：Actions [46218336418](https://github.com/Tuzhidingdong/chem-scitoolkit/actions/runs/46218336418)，Python 3.10/3.11/3.12，pytest tests/ -v，全部成功。
- PR #2：Actions [46219395153](https://github.com/Tuzhidingdong/chem-scitoolkit/actions/runs/46219395153)，Python 3.10/3.11/3.12 与 Windows windows-multiwfn-unit，执行 pytest tests/ -v 和 pytest tests/test_multiwfn_integration.py -v，全部成功。
- PR #5：Actions [46235954126](https://github.com/Tuzhidingdong/chem-scitoolkit/actions/runs/46235954126)，Python 3.10/3.11/3.12，pytest tests/ -v，全部成功。

Hosted CI 不能替代目标 Windows 主机上的真实 CP2K/Multiwfn 可执行文件、数据文件和计算验收。
