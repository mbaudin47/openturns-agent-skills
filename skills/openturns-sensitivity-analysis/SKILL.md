---
name: openturns-sensitivity-analysis
description: Perform global and local sensitivity analysis in OpenTURNS using Sobol' indices (Saltelli, Martinez, Jansen, Mauntz-Kucherenko), Taylor expansion importance factors (TaylorExpansionMoments), bootstrap confidence intervals, and PCE-based Sobol indices. Use when estimating first-order, second-order, or total Sobol' indices, computing Taylor-based variance decomposition and importance factors, generating Sobol designs of experiments, or plotting sensitivity bar charts.
---

# Sensitivity Analysis with OpenTURNS

Guidelines, essential classes, and idioms for conducting Sensitivity Analysis (GSA, Sobol' indices, and Taylor expansion importance factors) using OpenTURNS.

## When to Use

- Estimating first-order ($S_1$), second-order ($S_2$), and total-order ($S_T$) Sobol' indices.
- Generating dedicated Sobol' designs of experiments via `SobolIndicesExperiment`.
- Comparing sampling-based estimators (`SaltelliSensitivityAlgorithm`, `MartinezSensitivityAlgorithm`, `JansenSensitivityAlgorithm`, `MauntzKucherenkoSensitivityAlgorithm`).
- Quantifying estimator uncertainty with bootstrap confidence intervals.
- Computing exact analytical Sobol' indices from a Polynomial Chaos Expansion metamodel via `FunctionalChaosSobolIndices`.
- Evaluating first-order local sensitivity and variance decomposition via `ot.TaylorExpansionMoments` and extracting importance factors.
- Visualizing sensitivity indices with native OpenTURNS bar plots (`draw()`) or pie charts (`drawImportanceFactors()`).

---

## 1. Sampling-Based Sobol' Indices Workflow

### A. Principle and Cost
For an input vector with independent marginals and a scalar model $Y = g(\boldsymbol{X})$:
- **First order index:** $S_i = \operatorname{Var}(\mathbb{E}[Y \mid X_i]) / \operatorname{Var}(Y)$
- **Total order index:** $S_{Ti} = 1 - \operatorname{Var}(\mathbb{E}[Y \mid \boldsymbol{X}_{\sim i}]) / \operatorname{Var}(Y)$

The design of experiments requires specific paired evaluations:
- Without 2nd order indices: sample size is $N \times (d + 2)$.
- With 2nd order indices: sample size is $N \times (2d + 2)$.

### B. Standard Implementation

```python
import openturns as ot
from openturns.usecases import ishigami_function

# 1. Load or define model and input distribution
im = ishigami_function.IshigamiModel()
distribution = im.distribution
model = im.model

# 2. Build Sobol' design of experiments
size = 1000
computeSecondOrder = True
experiment = ot.SobolIndicesExperiment(distribution, size, computeSecondOrder)
inputDesign = experiment.generate()
outputDesign = model(inputDesign)

# 3. Estimate indices (Saltelli or Martinez)
sensitivityAnalysis = ot.SaltelliSensitivityAlgorithm(inputDesign, outputDesign, size)

# 4. Bootstrap confidence intervals (e.g. 95% level, 500 resamples)
sensitivityAnalysis.setBootstrapSize(500)
sensitivityAnalysis.setConfidenceLevel(0.95)

# 5. Extract results
first_order = sensitivityAnalysis.getFirstOrderIndices()
total_order = sensitivityAnalysis.getTotalOrderIndices()
first_order_ci = sensitivityAnalysis.getFirstOrderIndicesInterval()
total_order_ci = sensitivityAnalysis.getTotalOrderIndicesInterval()

if computeSecondOrder:
    second_order = sensitivityAnalysis.getSecondOrderIndices()

# 6. Plot native OpenTURNS graph
graph = sensitivityAnalysis.draw()
```

---

## 2. Choosing the Right Estimator

OpenTURNS provides several sampling-based algorithms with the same constructor `(inputDesign, outputDesign, size)`:

| Class | Properties & Recommended Use |
| :--- | :--- |
| `ot.SaltelliSensitivityAlgorithm` | Standard Saltelli formulation. Robust default choice. |
| `ot.MartinezSensitivityAlgorithm` | Based on correlation coefficients. Guarantees indices remain in $[-1, 1]$. Highly recommended when indices are close to zero. |
| `ot.JansenSensitivityAlgorithm` | Jansen estimator. Effective for total-order indices. |
| `ot.MauntzKucherenkoSensitivityAlgorithm` | Well-suited when total variance is difficult to estimate. |

---

## 3. Analytical Sobol' Indices via PCE

When a Polynomial Chaos Expansion (PCE) has been constructed, Sobol' indices can be derived analytically from the expansion coefficients at zero additional simulation cost:

```python
import openturns as ot

# Assuming pceResult is an ot.FunctionalChaosResult
pceSobol = ot.FunctionalChaosSobolIndices(pceResult)

dim = distribution.getDimension()
for i in range(dim):
    s1 = pceSobol.getSobolIndex(i)
    st = pceSobol.getSobolTotalIndex(i)
    print(f"X{i+1}: S1 = {s1:.4f}, ST = {st:.4f}")

# Second order interaction between X_i and X_j
s12 = pceSobol.getSobolIndex([0, 1])
```

---

## 4. Local Sensitivity & Importance Factors via Taylor Expansion

When computational budget is limited or when local sensitivity around the mean $\boldsymbol{\mu}$ is of interest, the First-Order Taylor expansion decomposes the output variance into individual input contributions:

$$\operatorname{Var}(Y) \approx \sum_{i=1}^d \left( \frac{\partial g}{\partial x_i}(\boldsymbol{\mu}) \right)^2 \operatorname{Var}(X_i)$$

The corresponding first-order **importance factors** ($\alpha_i^2$) quantify the fraction of output variance explained by each input $X_i$:

$$\text{IF}_i = \frac{\left( \frac{\partial g}{\partial x_i}(\boldsymbol{\mu}) \right)^2 \sigma_i^2}{\operatorname{Var}(Y)}$$

### Standard Implementation

```python
import openturns as ot

# 1. Define input distribution and model
# For Python functions with extreme input scales, always supply an analytical gradient:
def mySimulator(x):
    return [1.0 - x[0] * x[1]]

def myGradient(x):
    # Must return a native 2D Python list of floats (size n_in x n_out)
    return [[-x[1]], [-x[0]]]

g = ot.PythonFunction(2, 1, mySimulator, gradient=myGradient)

distX0 = ot.Normal(1.0, 0.1)
distX1 = ot.Normal(2.0, 0.2)
X = ot.JointDistribution([distX0, distX1])
XRV = ot.RandomVector(X)
Y = ot.CompositeRandomVector(g, XRV)

# 2. Compute moments and importance factors via Taylor expansion
taylor = ot.TaylorExpansionMoments(Y)

mean_1st = taylor.getMeanFirstOrder()
mean_2nd = taylor.getMeanSecondOrder()
cov_1st = taylor.getCovariance()
grad_mean = taylor.getGradientAtMean()
importance_factors = taylor.getImportanceFactors()

print("First order mean:", mean_1st)
print("Variance:", cov_1st[0, 0])
print("Importance factors:", importance_factors)

# 3. Plot native pie chart of importance factors
graph = taylor.drawImportanceFactors()
```

### Critical Caveat: Gradient Accuracy at Extreme Scales
When inputs $X_i$ operate at microscopic or astronomical scales (e.g. $\sigma \sim 10^{-11}$), OpenTURNS default finite difference gradient step sizes ($\approx 10^{-5}$) cause catastrophic numerical cancellation and loss of significance.
* **Always provide an exact analytical gradient** `gradient=myGradient` returning a native 2D Python list `[[...], [...]]`.
* Alternatively, configure `ot.CenteredFiniteDifferenceGradient` with an explicit `ot.ConstantStep` scaled to each marginal.

---

## 5. Best Practices & Pitfalls

1. **Independent Marginals:** Standard Sobol' index decomposition requires independent input variables. If inputs are dependent, consider HSIC indices (`ot.HSICEstimatorGlobalSensitivity`).
2. **Reusing Evaluations:** Always generate inputs using `ot.SobolIndicesExperiment` and evaluate the model once on `inputDesign`. Do not generate separate samples for first and total order.
3. **Negative Indices:** Due to sample variance, sampling estimators may yield slightly negative values for non-influential variables. Use `ot.MartinezSensitivityAlgorithm` or bootstrap confidence intervals to check if zero is inside the interval.
4. **Graph Rendering:** `sensitivityAnalysis.draw()` returns an `ot.Graph`. Display it with `openturns.viewer.View(graph)` or export it to file with `graph.draw("sobol.png")`.
