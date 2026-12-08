---
name: openturns-parallel-function
description: Accelerate OpenTURNS PythonFunction evaluations using multiprocessing parallelization (n_cpus), vectorized sample evaluation (func_sample with NumPy), and combined chunked parallel execution. Use when evaluating slow simulators in parallel, vectorizing functions for Monte Carlo or UQ algorithms, or benchmarking wrapper performance.
---

# Parallel and Vectorized PythonFunction in OpenTURNS

Guidelines, idioms, and best practices for accelerating function evaluations in OpenTURNS using `ot.PythonFunction` with multiprocessing parallelization (`n_cpus`), vectorization (`func_sample` with NumPy), and their combination.

## When to Use

- Wrapping Python simulators or numerical models within OpenTURNS for uncertainty quantification (UQ).
- Accelerating Monte Carlo simulations, sensitivity analyses (Sobol'), reliability algorithms, or optimization loops where function evaluation is the main computational bottleneck.
- Distributing costly point-by-point simulations over multiple CPU cores via `n_cpus`.
- Vectorizing analytical or NumPy-based models over an entire `ot.Sample` using `func_sample`.
- Combining `func_sample` and `n_cpus` for chunked parallel evaluation of batch-capable simulators.
- Accelerating gradient computations via finite differences, boosting algorithms relying on gradients (non-linear optimization, parameter calibration, FORM/SORM reliability).
- Benchmarking and profiling speedup vs. sequential evaluation.

---

## 1. The Four Execution Modes of PythonFunction

`ot.PythonFunction(inputDim, outputDim, func=None, func_sample=None, n_cpus=None, copy=False, ...)` provides four distinct execution pathways:

| Mode | Provided Arguments | Execution Pathway | Best Suited For |
|---|---|---|---|
| **Sequential** | `func` | Sequential Python loop over points. | Baseline, fast scalar models, rapid prototyping. |
| **Parallel (`n_cpus`)** | `func`, `n_cpus=N` | `multiprocessing.Pool` maps `func` across $N$ worker processes. | Costly simulators ($t_{\text{eval}} \gtrsim 1$–$10$ ms), FEM codes, ODE solvers. |
| **Vectorized (`func_sample`)** | `func_sample` | Single call evaluating the entire `ot.Sample` via NumPy. | Fast mathematical formulas, up to millions of points/sec. |
| **Parallel Vectorized** | `func_sample`, `n_cpus=N` | Splits `Sample` into $N$ chunks evaluated concurrently via `func_sample`. | Heavy batch simulations or multi-point external codes. |

---

## 2. Using the `n_cpus` Option

When `n_cpus` is specified without `func_sample`, OpenTURNS internally uses Python's `multiprocessing.Pool(processes=n_cpus)` and distributes evaluations via `p.map_async(func, X)`.

### Configuration Rules
- `n_cpus = -1`: uses all available CPU cores via `multiprocessing.cpu_count()`.
- `n_cpus = N` ($N \ge 2$): uses exactly $N$ worker processes.
- `n_cpus = 1` or `None`: runs sequentially in the main process without spawning subprocesses.

### Implementation Pattern

```python
import openturns as ot

def costly_simulator(x):
    """Point-by-point simulator (e.g., numerical integration, solver)."""
    # x is a lightweight proxy object supporting indexing: x[0], x[1], ...
    y0 = x[0] + 2.0 * x[1] - x[2] ** 2
    y1 = x[0] * x[1] + x[2]
    return [y0, y1]

# Parallel wrapper across all available CPUs
f_parallel = ot.PythonFunction(3, 2, func=costly_simulator, n_cpus=-1)

# Evaluate on an OpenTURNS Sample (transparently parallelized)
sample_in = ot.Normal(3).getSample(200)
sample_out = f_parallel(sample_in)
```

---

## 3. Implementing `func_sample` (Vectorization with NumPy)

While `func` receives one point and returns one point, `func_sample` receives a collection of points and computes the outputs simultaneously using vectorized NumPy operations.

### Key Rules for `func_sample`
1. **Lightweight Buffer Proxy:** The input `X` is an `openturns.memoryview.Buffer` proxy object. Wrap it with `X_arr = np.asarray(X)` for zero-copy NumPy array operations.
2. **2D Output Shape:** The returned object must be a 2D sequence of shape `(N, outputDim)`.
   - For multi-output models: `np.column_stack((y0, y1))` or `np.zeros((len(X), outputDim))`.
   - For single-output models (`outputDim == 1`): ensure the output is 2D, e.g., `y.reshape(-1, 1)` or `np.expand_dims(y, axis=1)`.
3. **Single-Point Fallback:** If `func` is omitted, OpenTURNS automatically implements single-point evaluation `f(point)` by wrapping the point into a 1-element sample.

### Implementation Pattern

```python
import numpy as np
import openturns as ot

def vectorized_simulator(X):
    """Evaluate N points simultaneously using NumPy vectorization."""
    X_arr = np.asarray(X)
    x0 = X_arr[:, 0]
    x1 = X_arr[:, 1]
    x2 = X_arr[:, 2]

    y0 = x0 + 2.0 * x1 - x2 ** 2
    y1 = x0 * x1 + x2

    # Shape must be (N, 2)
    return np.column_stack((y0, y1))

# Vectorized wrapper
f_vectorized = ot.PythonFunction(3, 2, func_sample=vectorized_simulator)

# Both sample and point evaluations are supported:
sample_out = f_vectorized(ot.Normal(3).getSample(1000))
point_out = f_vectorized([1.0, 2.0, 3.0])
```

---

## 4. Combining `func_sample` and `n_cpus`

When both `func_sample` and `n_cpus` are supplied:
```python
f_chunked = ot.PythonFunction(3, 2, func_sample=my_batch_simulator, n_cpus=4)
```
OpenTURNS divides the input `Sample` of size $N$ into `n_cpus` contiguous sub-samples:
$$\text{chunk}_r = X\left[r \times \frac{N}{n_{\text{cpus}}} : (r+1) \times \frac{N}{n_{\text{cpus}}}\right]$$
Each chunk is evaluated concurrently in the worker pool via `p.map(func_sample, chunks)`, and results are concatenated via `np.vstack`.

**When to combine both:**
- The simulator is computationally demanding per point or batch, AND
- The simulator can evaluate batches of points efficiently (e.g. multi-threaded C/Fortran libraries, batch solver calls, or vectorized chunk operations).

---

## 5. Critical Best Practices and Pitfalls

### A. Guard the Entry Point with `if __name__ == '__main__':`
Multiprocessing on Windows and macOS (using the `spawn` start method) re-imports the main script in child processes. You **must** guard script execution:

```python
if __name__ == '__main__':
    # Construct functions and run Monte Carlo / UQ algorithms here
    f = ot.PythonFunction(3, 2, func=costly_simulator, n_cpus=4)
```

### B. Define Callables at Module Top Level
Functions passed to `PythonFunction` (`func` or `func_sample`) must be picklable:
- Define them at module scope.
- Do **not** use local functions inside another function or class method unless they are top-level or picklable.
- Do **not** pass `lambda` functions when `n_cpus` is enabled.

### C. Amdahl's Law and Inter-Process Communication (IPC) Overhead
- **Trivial / Microsecond functions:** Spawning processes and pickling/unpickling data incurs an overhead of several milliseconds per batch. For fast analytical functions, `n_cpus` will be **slower** than sequential execution. Use `func_sample` (NumPy) or `ot.SymbolicFunction` instead.
- **Costly functions ($t_{\text{eval}} > 1$–$10$ ms):** Evaluation time dominates IPC overhead, delivering near-linear speedups across cores.

### D. Temporary Traceback Loss in Multiprocessing
Exceptions raised inside worker processes when using `n_cpus` may have their tracebacks suppressed by `multiprocessing`.
- **Debugging rule:** Always test and validate your simulator with `n_cpus=None` (or `n_cpus=1`) first. Once verified bug-free, enable `n_cpus`.

### E. Lightweight Buffer vs. OpenTURNS Point/Sample
The argument passed into `func` or `func_sample` is an internal `Buffer` proxy:
- Indexing works: `x[0]`, `X[:, 0]`.
- OpenTURNS methods fail: `x.getDimension()` raises `AttributeError: 'openturns.memoryview.Buffer' object has no attribute 'getDimension'`.
- If OpenTURNS methods are explicitly required inside `func`, convert with `x = ot.Point(x)` (at a slight performance cost).

---

## 6. Accelerating Finite-Difference Gradients and Gradient-Based Algorithms

When a custom `PythonFunction` does not provide an analytical gradient, OpenTURNS automatically computes gradients via finite differences (e.g., `CenteredFiniteDifferenceGradient` or `NonCenteredFiniteDifferenceGradient`).

### Computational Cost of Finite Differences
For an input vector of dimension $d$:
- **Forward finite differences:** requires $d$ perturbed evaluations:
  $$\frac{\partial g}{\partial x_i}(\boldsymbol{x}) \approx \frac{g(\boldsymbol{x} + h_i \boldsymbol{e}_i) - g(\boldsymbol{x})}{h_i}$$
- **Centered finite differences (default):** requires $2d$ perturbed evaluations:
  $$\frac{\partial g}{\partial x_i}(\boldsymbol{x}) \approx \frac{g(\boldsymbol{x} + h_i \boldsymbol{e}_i) - g(\boldsymbol{x} - h_i \boldsymbol{e}_i)}{2 h_i}$$

OpenTURNS groups these $2d$ perturbations into an internal `ot.Sample` and evaluates them via `_exec_sample`. When `n_cpus` or `func_sample` is configured on the `PythonFunction`, these perturbed evaluations are executed in parallel across the available CPU cores.

### High-Impact OpenTURNS Workflows Benefiting from Parallel Gradients

1. **Non-Linear Optimization (`ot.OptimizationAlgorithm`)**:
   Gradient-based optimizers (e.g., `NLopt`, `Cobyla`, `AbdoRackwitz`, SQP) query `f.gradient(x)` at every step. For costly physical simulators with $d = 8$ inputs, evaluating $2d = 16$ perturbed states in parallel with `n_cpus=8` speeds up each optimizer iteration by up to $5\times$.

2. **Parameter Calibration (`ot.CalibrationAlgorithm`)**:
   Calibration methods (`NonLinearLeastSquaresCalibration`, `GaussianNonLinearCalibration`) evaluate the Jacobian matrix $\nabla_{\boldsymbol{\theta}} g(\boldsymbol{x}_i, \boldsymbol{\theta})$ of the simulator with respect to parameters $\boldsymbol{\theta}$ across all experimental points. Parallelizing `PythonFunction` directly shortens Gauss-Newton or Levenberg-Marquardt steps.

3. **Structural Reliability (FORM / SORM)**:
   Algorithms such as `ot.FORM` and `ot.SORM` search for the design point (Most Probable Failure Point, MPFP) by solving a constrained optimization problem in standard Gaussian space. The limit state gradient $\nabla g(\boldsymbol{u})$ is computed repeatedly; parallel finite differences deliver substantial speedups when computing the Hasofer-Lind reliability index $\beta_{HL}$.

```python
import openturns as ot

# Costly physical simulator with input dimension d = 8
f_costly = ot.PythonFunction(8, 1, costly_physics_simulator, n_cpus=8)

# The 2*d = 16 centered perturbations are automatically distributed across the 8 CPUs
grad = f_costly.gradient([1.0] * 8)

# Gradient-based algorithms (FORM, SORM, Calibration, Optimization) directly benefit:
# FORM design point search evaluates gradients at each iteration step in parallel
event = ot.ThresholdEvent(ot.CompositeRandomVector(f_costly, X_distribution), ot.Greater(), threshold)
algo_form = ot.FORM(ot.Cobyla(), event, X_distribution.getMean())
algo_form.run()
```

---

## 7. Summary Comparison & Decision Guide

```
Is the simulator analytical / easily vectorizable in NumPy?
├── YES ──> Use func_sample (Vectorized)
└── NO
    Is the evaluation time per point costly (t_eval > 1 ms)?
    ├── YES ──> Use func with n_cpus=-1 (Multiprocessing)
    │           (Can combine with func_sample if batchable)
    └── NO  ──> Use standard func (Sequential)
```

## 8. Performance Benchmarking Pattern

To empirically measure and demonstrate parallel gains:
1. **Geometric Sample Growth:** Scale sample size geometrically ($N_{k+1} = 2 \times N_k$) starting from small sample sizes ($N_0 = 25$) up to heavy loads.
2. **Dynamic Stopping Criterion:** Stop the benchmark as soon as sequential evaluation reaches a time budget (e.g. $t_{\text{seq}} \ge 2.0\text{ s}$), avoiding runaway execution times while ensuring CPUs are fully saturated.
3. **Dual Visualization:**
   - **Log-Log Execution Time:** Shows the vertical gap between sequential and parallel evaluation times.
   - **Speedup Curve ($S(N) = T_{\text{seq}} / T_{\text{par}}$):** Highlights how speedup rises from near $1\times$ at small $N$ (due to IPC initialization overhead) toward ideal linear speedup as CPU saturation is achieved.

A complete, self-contained demonstration script implementing this pattern and generating dual OpenTURNS performance graphs is available at:
`skills/openturns-parallel-function/scripts/benchmark_parallel_function.py`
