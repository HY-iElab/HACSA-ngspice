# Viewing and reusing results / 결과 확인과 재사용

<details open>
<summary><strong>English</strong></summary>

<a id="en"></a>

Run the example with the following command.

```bash
python hacsa.py sample_manual.json
```

`sample_manual.json` sets `run_name` to `"fc"`. The working and result folders are `temp_{run_name}` and `result_{run_name}` (`temp` and `result` if `run_name` is empty). This guide assumes `AutoCircuit` and the default store, [StoreParetoFront](#en-why-save-the-pareto-set).

<a id="en-generated-folders-and-files"></a>

## Generated folders and files

The folder structure below assumes that some designs are retained. The number of numbered files depends on the evaluation batch size and the number of retained designs.

```text
HACSA-ngspice/
├── sample_manual.json
├── sample/
│   ├── deck_fc
│   └── pdk
├── temp_{run_name}/
│   ├── pdk
│   ├── 0
│   ├── 1
│   ├── ...
│   ├── param_0
│   ├── param_1
│   ├── ...
│   ├── spec_0
│   ├── spec_1
│   ├── ...
│   └── error/
└── result_{run_name}/
    ├── best_param
    ├── best_spec
    ├── param_0
    ├── param_1
    ├── ...
    └── result_spec.csv
```

| File | Contents and purpose |
|---|---|
| `sample_manual.json` | Example run configuration, including search ranges, targets, and weights |
| `sample/deck_fc`, `sample/pdk` | Input deck and the model file it includes |
| `temp_{run_name}/pdk` | Model file copied from `deck_imports` into the working folder |
| `temp_{run_name}/0`, `temp_{run_name}/1`, ... | [Runnable copies](#en-how-files-are-created-during-a-run) of the input deck, named with numbers and no extension |
| `temp_{run_name}/param_i` | Parameters used to simulate design i in the batch |
| `temp_{run_name}/spec_i` | Specs of design i |
| `temp_{run_name}/post_i` | Runnable copy of the post deck, using the same `param_i` |
| `temp_{run_name}/post_spec_i` | Specs written by the post deck |
| `temp_{run_name}/error/` | Parameter files saved when the deck at `deck_path` produces no `spec_i` |
| `result_{run_name}/best_param`, `result_{run_name}/best_spec` | Parameters and specs of the design with the highest FoM; the last line of `best_spec` also records the FoM |
| `result_{run_name}/param_i` | Parameters of retained design i, corresponding to the CSV row whose `idx` is i |
| `result_{run_name}/result_spec.csv` | [Table of indices, FoMs, and specs](#en-comparing-designs-in-the-csv) for the retained designs |

The working folder, `temp_{run_name}`, reuses the same numbers for each batch, so it does not contain the full evaluation history. `result_{run_name}` assigns new numbers to retained designs. **Do not assume that `temp_{run_name}/param_0` and `result_{run_name}/param_0` represent the same design.**

`best_param` and `best_spec` are saved whenever the best FoM improves during the run. `result_{run_name}/param_i` and the CSV are saved when optimization finishes. If no designs pass the retention criteria, the CSV contains only column headers and no `param_i` files are saved.

Rerunning with the same `run_name` replaces both folders, so copy any results you want to keep elsewhere before running again.

To simulate a saved design again, use `.include` in your deck to load its `param_i` or `best_param` file, then run the deck directly with SPICE.

<a id="en-comparing-designs-in-the-csv"></a>

## Comparing designs in the CSV

Open `result_{run_name}/result_spec.csv` in a spreadsheet application. If it appears in a single column, set the delimiter to a comma. For `sample/deck_fc`, the first CSV row is:

```csv
idx,fom,negative_total_current_uA,gain_db,log10_ugbw,pm_deg,cmrr_db
```

- `idx`: Number of the corresponding `param_{idx}` file in the same folder. Use this value to find the file, even after sorting, rather than the row number.
- `fom`: Design's FoM; higher is better. The CSV is not sorted by FoM.
- Remaining columns: Specs in the deck's output order. Each row represents one design.

With [post evaluation](ADVANCED_USE.md#en-post-evaluation), spec columns from `post_deck_path` follow those from `deck_path`. The CSV and `best_spec` use the same spec order, leave unmeasured specs blank, and record failed specs as `-1e10`.

Sort by `fom` or a spec of interest to select candidates, and plot two specs on the X and Y axes of a scatter plot to explore their relationship. For example, plot supply current against unity-gain bandwidth.

The CSV preserves the signs and units used by the deck. With the column order above and the first data row at row 2, use these formulas to recover the physical quantities.

| Stored spec | Meaning | Formula for a new column |
|---|---|---|
| `negative_total_current_uA` | Supply current with its sign reversed | `=-C2` gives supply current in µA |
| `log10_ugbw` | Base-10 logarithm of unity-gain bandwidth in Hz | `=10^E2` gives unity-gain bandwidth in Hz |

Fill the formulas down the remaining rows and create a scatter plot of the two new columns.

<a id="en-why-save-the-pareto-set"></a>

## Why save the Pareto set?

`StoreParetoFront` retains the Pareto set of designs whose specs all meet or exceed `reject_spec`. A design is excluded if another is at least as good in every spec and better in at least one.

In this example, higher values are better for both specs (gain and bandwidth), and the retention thresholds are 50 dB and 5 MHz, respectively.

| Design | Gain (dB) | Bandwidth (MHz) | Retention decision |
|---|---:|---:|---|
| A | 60 | 10 | Retain. Higher bandwidth than B |
| B | 65 | 8 | Retain. Higher gain than A |
| C | 55 | 7 | Exclude. Both specs are lower than those of A and B |
| D | 45 | 15 | Exclude. Gain is below the retention threshold |

A and B show the trade-off between gain and bandwidth. Retaining only these candidates lets you choose a design for the performance you need without reviewing many unnecessary parameter files. If all specs are identical, only one design is retained. Selection uses the specs rather than the FoM.

Pareto selection still applies when `reject_spec` is omitted. `target_spec` sets the targets used for the FoM and early stopping; it is separate from the retention thresholds in `reject_spec`.

Unmeasured post specs are treated as `-inf` in Pareto comparisons. If `reject_spec` sets a finite threshold for a post spec, designs without that measurement are excluded.

`best_param` and `best_spec` are saved independently of `reject_spec`, so their design may not appear in the CSV.

<a id="en-how-files-are-created-during-a-run"></a>

## How files are created during a run

The input deck is copied for each design, with its parameter and spec paths replaced, and the copy is run. For design 0 in a batch, `temp_{run_name}/0` uses the following substitutions.

| Input deck | Runnable copy `temp_{run_name}/0` |
|---|---|
| `.include @PARAM_PATH@` | `.include param_0` |
| `> @SPEC_PATH@` | `> spec_0` |
| `>> @SPEC_PATH@` | `>> spec_0` |

`temp_{run_name}/1` uses `param_1` and `spec_1` in the same places. The circuit and analysis commands come from the input deck. Files in `deck_imports` are copied into the working folder under their original names.

Example `param_i` format:

```spice
.param R0=10k
.param C0=100f
```

The solver's design variable values in 0–1 are converted to actual values using the ranges and increments in `design_space`, then written to the file. ngspice uses the included `.param` values for `{R0}`, `{C0}`, and other variables in the deck. See [Design space definition in the README](../README.md#en-design-space-definition) for the conversion rules.

ngspice runs the copied deck from `temp_{run_name}`, and the deck's `echo` commands create `spec_i`. Example spec file format:

```text
negative_total_current_uA -5.2
gain_db 60
```

`>` writes a new file; `>>` appends lines. HACSA reads the values in the deck's spec output order, computes the FoM, and passes the design variables, specs, and FoM to the store. The FoM is recorded separately in `best_spec` and the results CSV.

If `spec_i` is missing after running the deck at `deck_path`, the corresponding parameter file is saved under a name such as `error/param_0_3`, using the number of files already in `error` and the design's index within the batch. The specs from that deck are filled with `-1e10`.

After optimization, the retained design variables are used to create `param_i` files in the results folder, and the specs and FoM are written to the CSV under the same indices. The results folder contains `result_spec.csv` instead of a separate `spec_i` file for each design.

</details>

<details>
<summary><strong>한국어</strong></summary>

<a id="ko"></a>

다음 명령으로 예제를 실행한다.

```bash
python hacsa.py sample_manual.json
```

`sample_manual.json`의 `run_name`은 `"fc"`이다. 작업 폴더는 `temp_{run_name}`, 결과 폴더는 `result_{run_name}`이며, `run_name`이 빈 문자열이면 각각 `temp`, `result`를 사용한다. `AutoCircuit`과 기본 저장소 [StoreParetoFront](#ko-pareto-set을-저장하는-이유)를 기준으로 설명한다.

<a id="ko-생성되는-폴더와-파일"></a>

## 생성되는 폴더와 파일

보관할 설계안이 있을 때의 폴더 구조이다. 번호가 붙은 파일 수는 평가한 batch 크기와 보관한 설계안 수에 따라 달라진다.

```text
HACSA-ngspice/
├── sample_manual.json
├── sample/
│   ├── deck_fc
│   └── pdk
├── temp_{run_name}/
│   ├── pdk
│   ├── 0
│   ├── 1
│   ├── ...
│   ├── param_0
│   ├── param_1
│   ├── ...
│   ├── spec_0
│   ├── spec_1
│   ├── ...
│   └── error/
└── result_{run_name}/
    ├── best_param
    ├── best_spec
    ├── param_0
    ├── param_1
    ├── ...
    └── result_spec.csv
```

| 파일 | 내용과 용도 |
|---|---|
| `sample_manual.json` | 탐색 범위, target, weight 등의 실행 설정 예시 |
| `sample/deck_fc`, `sample/pdk` | 입력 deck과 그 deck이 include하는 모델 파일 |
| `temp_{run_name}/pdk` | `deck_imports`에서 작업 폴더로 복사한 모델 파일 |
| `temp_{run_name}/0`, `temp_{run_name}/1`, ... | 입력 deck의 [실행용 복제본](#ko-실행-중-파일이-만들어지는-과정). 확장자 없이 번호를 이름으로 사용한다 |
| `temp_{run_name}/param_i` | batch의 i번째 설계안을 시뮬레이션할 parameter |
| `temp_{run_name}/spec_i` | i번째 설계안의 spec |
| `temp_{run_name}/post_i` | 추가 deck의 실행용 복사본. 같은 `param_i`를 사용한다 |
| `temp_{run_name}/post_spec_i` | 추가 deck이 기록한 spec |
| `temp_{run_name}/error/` | `deck_path`의 deck이 `spec_i`를 만들지 못했을 때 보관하는 param 파일 |
| `result_{run_name}/best_param`, `result_{run_name}/best_spec` | 최고 FoM을 얻은 설계안의 parameter와 spec. `best_spec` 마지막 줄에는 FoM도 기록한다 |
| `result_{run_name}/param_i` | 최종 보관한 i번째 설계안의 parameter. CSV의 `idx`가 i인 행에 대응한다 |
| `result_{run_name}/result_spec.csv` | 최종 보관한 설계안들의 [index, FoM, spec을 모은 표](#ko-csv로-설계안-비교하기) |

작업 폴더 `temp_{run_name}`는 batch마다 같은 번호를 재사용하므로 전체 평가 이력은 아니다. `result_{run_name}`는 보관한 설계안에 새 번호를 붙인다. **`temp_{run_name}/param_0`와 `result_{run_name}/param_0`는 같은 설계안이라고 볼 수 없다.**

`best_param`·`best_spec`은 실행 중 최고 FoM 갱신 시, `result_{run_name}/param_i`와 CSV는 최적화 완료 시 저장한다. 보관 기준을 통과한 설계안이 없으면 CSV에는 열 이름만 있고 `param_i`는 없다.

같은 `run_name`으로 재실행하면 두 폴더를 교체하므로, 보관할 결과는 미리 다른 곳으로 복사한다.

저장한 설계안을 다시 시뮬레이션하려면, 사용할 deck에서 해당 `param_i` 또는 `best_param` 파일을 `.include`하고 SPICE로 직접 실행한다.

<a id="ko-csv로-설계안-비교하기"></a>

## CSV로 설계안 비교하기

`result_{run_name}/result_spec.csv`를 스프레드시트 프로그램으로 연다(한 열로 읽히면 구분자를 쉼표로 지정한다). `sample/deck_fc`의 CSV 첫 행은 다음과 같다.

```csv
idx,fom,negative_total_current_uA,gain_db,log10_ugbw,pm_deg,cmrr_db
```

- `idx`: 같은 폴더의 `param_{idx}` 번호. 정렬 후에도 행 번호 대신 이 값으로 찾는다.
- `fom`: 설계안의 FoM(클수록 좋음). CSV는 FoM 순서로 정렬하지 않는다.
- 나머지 열: deck의 저장 순서대로 기록한 spec. 한 행이 한 설계안이다.

[추가 평가](ADVANCED_USE.md#ko-post-evaluation)를 쓰면 `deck_path`의 spec 열 다음 순서로 `post_deck_path`의 spec 열이 기록된다. CSV와 `best_spec`은 같은 spec 순서로 미측정 spec을 빈칸으로, 측정 실패값을 `-1e10`으로 기록한다.

`fom`이나 관심 있는 spec으로 정렬해 후보를 고르고, 두 spec을 X·Y축으로 한 산점도로 관계를 살펴본다. 예를 들어 전원 전류와 단위 이득 대역폭의 산점도를 그린다.

CSV에는 deck에서 바꾼 부호와 단위가 그대로 저장된다. 위 열 순서에서 첫 데이터가 2행이면 다음 수식으로 물리량을 읽는다.

| 저장된 spec | 의미 | 새 열에 넣을 수식 |
|---|---|---|
| `negative_total_current_uA` | 전원 전류의 부호를 반전한 값 | `=-C2`로 전원 전류를 µA 단위로 읽는다 |
| `log10_ugbw` | 단위 이득 대역폭을 Hz로 나타낸 값의 `log10` | `=10^E2`로 단위 이득 대역폭을 Hz 단위로 읽는다 |

수식을 아래 행에도 적용해 두 열의 산점도를 만든다.

<a id="ko-pareto-set을-저장하는-이유"></a>

## Pareto set을 저장하는 이유

`StoreParetoFront`는 모든 spec이 `reject_spec` 이상인 설계안 중 Pareto set을 보관한다. 다른 설계안이 모든 spec에서 같거나 더 좋고, 하나 이상에서 더 좋으면 해당 설계안은 제외한다.

두 spec(gain, 대역폭)이 클수록 좋고, 저장 하한이 각각 50 dB, 5 MHz인 예시이다.

| 설계안 | Gain (dB) | 대역폭 (MHz) | 보관 여부 |
|---|---:|---:|---|
| A | 60 | 10 | 보관. B보다 대역폭이 높다 |
| B | 65 | 8 | 보관. A보다 gain이 높다 |
| C | 55 | 7 | 제외. A와 B보다 두 spec이 모두 낮다 |
| D | 45 | 15 | 제외. Gain이 저장 하한에 미달한다 |

A와 B는 gain·대역폭의 trade-off를 보여준다. 이런 후보만 남기면 많은 불필요한 parameter 파일을 살피지 않고 필요한 성능에 따라 설계안을 고를 수 있다. 모든 spec이 같으면 하나만 보관하며, 선별에는 FoM 대신 spec들을 사용한다.

`reject_spec`을 생략해도 Pareto 선별은 적용한다. `target_spec`은 FoM과 조기 종료에 쓰는 목표이며, 저장 하한인 `reject_spec`과 별개이다.

미측정 추가 spec은 Pareto 비교에서 `-inf`로 취급한다. 추가 spec의 `reject_spec`을 유한한 값으로 지정하면, 그 spec을 측정하지 않은 설계안은 보관하지 않는다.

`best_param`·`best_spec`은 `reject_spec`과 무관하게 저장되므로, 해당 설계안이 CSV에 없을 수 있다.

<a id="ko-실행-중-파일이-만들어지는-과정"></a>

## 실행 중 파일이 만들어지는 과정

입력 deck은 설계안마다 parameter·spec 경로를 바꿔 복제해 실행한다. batch의 0번째 설계안에 쓸 `temp_{run_name}/0`의 치환 예시이다.

| 입력 deck | 실행용 복제본 `temp_{run_name}/0` |
|---|---|
| `.include @PARAM_PATH@` | `.include param_0` |
| `> @SPEC_PATH@` | `> spec_0` |
| `>> @SPEC_PATH@` | `>> spec_0` |

`temp_{run_name}/1`에서는 같은 자리에 `param_1`, `spec_1`을 쓴다. 복제본의 회로·해석 명령은 입력 deck에서 가져온다. `deck_imports`의 파일은 원래 이름으로 작업 폴더에 복사한다.

`param_i`의 형식 예시이다.

```spice
.param R0=10k
.param C0=100f
```

solver의 0~1 설계 변수는 `design_space`의 범위·간격에 맞는 실제 값으로 변환해 기록한다. ngspice는 deck의 `{R0}`, `{C0}` 등에 include한 `.param` 값을 사용한다. 변환 규칙은 [README의 Design Space 정의](../README.md#ko-design-space-정의)를 참고한다.

ngspice는 `temp_{run_name}` 안에서 복제본을 실행하고, deck의 `echo` 명령으로 `spec_i`를 만든다. 다음은 spec 파일의 형식 예시이다.

```text
negative_total_current_uA -5.2
gain_db 60
```

`>`는 파일을 새로 쓰고, `>>`는 뒤에 줄을 붙인다. HACSA는 값들을 deck의 spec 저장 순서대로 읽어 FoM을 계산하고, 저장소에 설계 변수·spec·FoM을 전달한다. FoM은 `best_spec`과 결과 CSV에 별도로 기록된다.

`deck_path`의 deck을 실행한 뒤 `spec_i`가 없으면 해당 param을 `error/param_0_3`처럼 `error`의 기존 파일 수와 batch 내 번호를 붙여 보관하고, 해당 deck의 spec을 `-1e10`으로 채운다.

최적화 후 보관한 설계 변수로 결과 폴더의 `param_i`를 만들고, 같은 번호의 spec·FoM을 CSV에 쓴다. 결과 폴더에는 설계안별 `spec_i` 대신 `result_spec.csv`를 저장한다.

</details>
