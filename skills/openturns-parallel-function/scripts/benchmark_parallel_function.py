"""
Target Version: OpenTURNS 1.27

Benchmark and performance comparison of OpenTURNS PythonFunction wrappers:
1. Sequential evaluation with func
2. Multiprocessing parallel evaluation with n_cpus
3. Vectorized sample evaluation with func_sample (NumPy)
4. Chunked parallel evaluation combining func_sample and n_cpus

Demonstrates performance gains under sustained CPU load with a dynamic stopping
criterion (running until sequential time exceeds 2.0 seconds) and generates a
dual performance graph (Elapsed Time and Speedup curves).
"""

import multiprocessing
import time
import numpy as np
import openturns as ot
import openturns.viewer as otv


# -----------------------------------------------------------------------------
# 1. Simulator Definitions (must be top-level for multiprocessing pickling)
# -----------------------------------------------------------------------------


def costly_simulator(x):
    """Point-by-point simulator with non-trivial computation per point.

    Simulates a heavy numerical loop (e.g. quadrature, ODE or finite difference step).

    Parameters
    ----------
    x : sequence of float of length 3
        Input point [x0, x1, x2].

    Returns
    -------
    list of float of length 2
        Outputs [y0, y1].
    """
    val = 0.0
    for k in range(5000):
        val += np.sin(x[0] + k * 1e-4) * np.cos(x[1] + k * 1e-4)
    y0 = val + x[2]
    y1 = x[0] * x[1] - x[2] ** 2
    return [y0, y1]


def costly_simulator_sample(X):
    """Batch-capable evaluation of costly_simulator on a sample buffer.

    Parameters
    ----------
    X : 2D sequence of float of shape (N, 3)
        Sample buffer proxy.

    Returns
    -------
    np.ndarray of shape (N, 2)
        Output evaluations.
    """
    X_arr = np.asarray(X)
    n = len(X_arr)
    y = np.empty((n, 2))
    for i in range(n):
        y[i] = costly_simulator(X_arr[i])
    return y


def fast_analytical(x):
    """Fast analytical function evaluated point by point."""
    y0 = x[0] + x[1] + x[2]
    y1 = x[0] - x[1] * x[2]
    return [y0, y1]


def fast_analytical_sample(X):
    """Fully vectorized evaluation of fast_analytical via NumPy arrays."""
    X_arr = np.asarray(X)
    x0 = X_arr[:, 0]
    x1 = X_arr[:, 1]
    x2 = X_arr[:, 2]
    y0 = x0 + x1 + x2
    y1 = x0 - x1 * x2
    return np.column_stack((y0, y1))


# -----------------------------------------------------------------------------
# 2. Helper Functions
# -----------------------------------------------------------------------------


def measure_elapsed_time(function, sample):
    """Measure the elapsed wall-clock time for evaluating a function on a sample.

    Parameters
    ----------
    function : ot.Function
        OpenTURNS function wrapper.
    sample : ot.Sample
        Input design of experiments.

    Returns
    -------
    float
        Elapsed time in seconds.
    ot.Sample
        Output evaluations.
    """
    t_start = time.time()
    output = function(sample)
    t_elapsed = time.time() - t_start
    return t_elapsed, output


def create_cloud_and_curve(x_data, y_data, color, legend, point_style, line_style):
    """Create a combined Cloud and Curve drawable for an OpenTURNS Graph."""
    drawable_list = []

    cloud = ot.Cloud(x_data, y_data)
    cloud.setPointStyle(point_style)
    cloud.setColor(color)
    cloud.setLegend(legend)
    drawable_list.append(cloud)

    curve = ot.Curve(x_data, y_data)
    curve.setLineStyle(line_style)
    curve.setColor(color)
    curve.setLegend("")
    drawable_list.append(curve)

    return drawable_list


# -----------------------------------------------------------------------------
# 3. Main Benchmark Execution
# -----------------------------------------------------------------------------


def main():
    print("=" * 75)
    print("OpenTURNS PythonFunction Parallel Benchmark (Sustained CPU Load)")
    print("=" * 75)

    # Detect available CPU cores (target 8 CPUs)
    available_cpus = multiprocessing.cpu_count()
    n_workers = min(8, available_cpus)
    print(f"Hardware cores detected: {available_cpus} (using n_cpus={n_workers})")

    # Define input distribution: 3 independent standard normals
    input_distribution = ot.JointDistribution([ot.Normal(0.0, 1.0)] * 3)

    # -------------------------------------------------------------------------
    # Part 1: Correctness Validation
    # -------------------------------------------------------------------------
    print("\n--- 1. Validation of Numerical Consistency ---")
    test_sample = input_distribution.getSample(20)

    f_seq = ot.PythonFunction(3, 2, func=costly_simulator)
    f_par = ot.PythonFunction(3, 2, func=costly_simulator, n_cpus=n_workers)
    f_vec = ot.PythonFunction(3, 2, func_sample=costly_simulator_sample)
    f_par_vec = ot.PythonFunction(
        3, 2, func_sample=costly_simulator_sample, n_cpus=n_workers
    )

    out_seq = np.asarray(f_seq(test_sample))
    out_par = np.asarray(f_par(test_sample))
    out_vec = np.asarray(f_vec(test_sample))
    out_par_vec = np.asarray(f_par_vec(test_sample))

    diff_par = np.max(np.abs(out_seq - out_par))
    diff_vec = np.max(np.abs(out_seq - out_vec))
    diff_par_vec = np.max(np.abs(out_seq - out_par_vec))

    print(f"Max discrepancy (Sequential vs Parallel):     {diff_par:.2e}")
    print(f"Max discrepancy (Sequential vs Vectorized):   {diff_vec:.2e}")
    print(f"Max discrepancy (Sequential vs Par-Vectorized): {diff_par_vec:.2e}")
    assert diff_par < 1e-12, "Parallel output mismatch!"
    assert diff_vec < 1e-12, "Vectorized output mismatch!"
    assert diff_par_vec < 1e-12, "Chunked parallel output mismatch!"
    print("All wrapper variants yield strictly identical numerical results.")

    # -------------------------------------------------------------------------
    # Part 2: Sustained Load Benchmark with Dynamic Stopping Criterion (>= 2.0s)
    # -------------------------------------------------------------------------
    maximum_time = 2.0  # Stop once sequential time reaches or exceeds 2.0 seconds
    sample_size = 25
    sample_size_factor = 2.0
    max_iterations = 15

    print(f"\n--- 2. Costly Simulator Benchmark (Target: Seq >= {maximum_time:.1f}s) ---")
    print(f"{'N':>6} | {'Seq (s)':>8} | {'Par (s)':>8} | {'Speedup':>8} | {'Par+Vec (s)':>11} | {'Speedup PV':>11}")
    print("-" * 68)

    sample_sizes = []
    times_seq = []
    times_par = []
    times_par_vec = []
    speedups_par = []
    speedups_par_vec = []

    for it in range(max_iterations):
        batch_sample = input_distribution.getSample(sample_size)

        t_s, _ = measure_elapsed_time(f_seq, batch_sample)
        t_p, _ = measure_elapsed_time(f_par, batch_sample)
        t_pv, _ = measure_elapsed_time(f_par_vec, batch_sample)

        speedup_p = t_s / t_p if t_p > 0 else 1.0
        speedup_pv = t_s / t_pv if t_pv > 0 else 1.0

        sample_sizes.append(sample_size)
        times_seq.append(t_s)
        times_par.append(t_p)
        times_par_vec.append(t_pv)
        speedups_par.append(speedup_p)
        speedups_par_vec.append(speedup_pv)

        print(
            f"{sample_size:6d} | {t_s:8.3f} | {t_p:8.3f} | {speedup_p:7.2f}x | "
            f"{t_pv:11.3f} | {speedup_pv:10.2f}x"
        )

        if t_s >= maximum_time:
            print(f"Stopping criterion reached: Sequential time ({t_s:.2f}s) >= {maximum_time:.1f}s.")
            break

        sample_size = int(sample_size * sample_size_factor)

    # -------------------------------------------------------------------------
    # Part 3: Analytical Function: NumPy Vectorization vs IPC Overhead
    # -------------------------------------------------------------------------
    print("\n--- 3. Fast Analytical Function: NumPy Vectorization vs Overhead ---")
    n_analytical = 100_000
    sample_analytical = input_distribution.getSample(n_analytical)

    f_ana_seq = ot.PythonFunction(3, 2, func=fast_analytical)
    f_ana_vec = ot.PythonFunction(3, 2, func_sample=fast_analytical_sample)

    t_ana_seq, _ = measure_elapsed_time(f_ana_seq, sample_analytical)
    t_ana_vec, _ = measure_elapsed_time(f_ana_vec, sample_analytical)
    speedup_numpy = t_ana_seq / t_ana_vec if t_ana_vec > 0 else 0.0

    print(f"Sample size N = {n_analytical:,} points:")
    print(f"  - Point-by-point (func):          {t_ana_seq:.4f} s ({n_analytical / t_ana_seq:,.0f} pts/s)")
    print(f"  - Vectorized NumPy (func_sample): {t_ana_vec:.4f} s ({n_analytical / t_ana_vec:,.0f} pts/s)")
    print(f"  - Vectorization Speedup:          x{speedup_numpy:.1f}")

    # -------------------------------------------------------------------------
    # Part 4: Native OpenTURNS Dual Performance Plot
    # -------------------------------------------------------------------------
    print("\n--- 4. Generating OpenTURNS Dual Performance Plots ---")
    palette = ot.Drawable.BuildDefaultPalette(4)
    x_sample = ot.Sample([[s] for s in sample_sizes])

    # Left Graph: Elapsed Time vs Sample Size (Log-Log)
    graph_time = ot.Graph(
        "Execution Time vs Sample Size",
        "Sample Size N",
        "Elapsed Time (s)",
        True,
    )
    graph_time.setLogScale(ot.GraphImplementation.LOGXY)

    draw_seq = create_cloud_and_curve(
        x_sample,
        ot.Sample([[t] for t in times_seq]),
        palette[0],
        "Sequential (func)",
        "circle",
        "solid",
    )
    draw_par = create_cloud_and_curve(
        x_sample,
        ot.Sample([[t] for t in times_par]),
        palette[1],
        f"Parallel (n_cpus={n_workers})",
        "diamond",
        "dashed",
    )
    draw_par_vec = create_cloud_and_curve(
        x_sample,
        ot.Sample([[t] for t in times_par_vec]),
        palette[2],
        f"Chunked Par (func_sample, {n_workers} cpus)",
        "triangledown",
        "dotdash",
    )

    for d in draw_seq + draw_par + draw_par_vec:
        graph_time.add(d)

    graph_time.setLegendPosition("upper left")
    graph_time.setLegendCorner((1.0, 1.0))

    # Right Graph: Measured Speedup vs Sample Size (Log-X)
    graph_speedup = ot.Graph(
        f"Parallel Speedup (Up to {n_workers} CPUs)",
        "Sample Size N",
        "Speedup Factor S = T_seq / T_par",
        True,
    )
    graph_speedup.setLogScale(ot.GraphImplementation.LOGX)

    draw_spd_par = create_cloud_and_curve(
        x_sample,
        ot.Sample([[s] for s in speedups_par]),
        palette[1],
        f"Parallel (n_cpus={n_workers})",
        "diamond",
        "dashed",
    )
    draw_spd_vec = create_cloud_and_curve(
        x_sample,
        ot.Sample([[s] for s in speedups_par_vec]),
        palette[2],
        f"Chunked Par (func_sample, {n_workers} cpus)",
        "triangledown",
        "dotdash",
    )

    # Ideal linear speedup horizontal reference line
    ideal_x = ot.Sample([[sample_sizes[0]], [sample_sizes[-1]]])
    ideal_y = ot.Sample([[n_workers], [n_workers]])
    curve_ideal = ot.Curve(ideal_x, ideal_y)
    curve_ideal.setLineStyle("dotted")
    curve_ideal.setColor("red")
    curve_ideal.setLegend(f"Ideal Speedup ({n_workers}x)")
    graph_speedup.add(curve_ideal)

    for d in draw_spd_par + draw_spd_vec:
        graph_speedup.add(d)

    graph_speedup.setLegendPosition("upper left")
    graph_speedup.setLegendCorner((1.0, 1.0))

    # Combine into a 2x1 GridLayout (top and bottom graphs)
    grid = ot.GridLayout(2, 1)
    grid.setGraph(0, 0, graph_time)
    grid.setGraph(1, 0, graph_speedup)

    fig_filename = "skills/openturns-parallel-function/scripts/benchmark_parallel_function.png"
    view = otv.View(grid, figure_kw={"figsize": (8.0, 8.5)})
    view.getFigure().subplots_adjust(hspace=0.38)
    view.getFigure().savefig(fig_filename, bbox_inches="tight")
    print(f"Saved dual performance figure to: {fig_filename}")

    print("\nBenchmark completed successfully.")


if __name__ == "__main__":
    main()
