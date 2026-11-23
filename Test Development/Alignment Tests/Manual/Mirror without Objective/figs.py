# UPDATE THE RIGHT-UP artifact here: https://docs.google.com/document/d/1kmRYza2wZ9itcPz727VhRgXTS_tdLoFJ95T8oEbI7eY/edit?tab=t.0

import numpy as np
import matplotlib.pyplot as plt

title = 'Manual Alignment: Mirror without Objective' # test results WITHOUT the objective
signal_to_probe = [ # test results WITHOUT the objective
    [0, -4],
    [-20,-24.9],
    [-15,-18.9],
    [-10,-13.9],
    [-5,-8.8],
    [0,-3.7],
    [0.2,-3.6],
    [4.1,0.1],
]

title = 'Manual Alignment: Mirror with Objective' # test results WITH the objective
signal_to_probe = [# test results WITH the objective
    [0,-14.4],
    [7.7,-6.7],
    [5,-9.3],
    [0,-14.3],
    [-5,-19.3],
    [-10,-24.3],
    [-10,-24.4],
    [-15,-28.9],
    [-15,-28.8],
    [-20,None],
]

x_values = [point[0] for point in signal_to_probe if point[1] is not None]
y_values = [point[1] for point in signal_to_probe if point[1] is not None]
average_offset = np.mean(np.array(y_values) - np.array(x_values))
fit = np.polyfit(x_values, y_values, 1)
slope = fit[0]
fitted_values = np.polyval(fit, x_values)
ss_res = np.sum((np.array(y_values) - fitted_values) ** 2)
ss_tot = np.sum((np.array(y_values) - np.mean(y_values)) ** 2)
r_squared = 1 - ss_res / ss_tot
plt.plot(x_values, fitted_values, color='orange')

ax = plt.gca()
ax.scatter(x_values, y_values)
ax.text(
    0.98,
    0.02,
    f"LS Best fit Slope: {slope:.3f}\n"
    f"R²: {r_squared:.4f}\n"
    f"Average dBm offset: {average_offset:.3f}",
    transform=ax.transAxes,
    ha="right",
    va="bottom",
    bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "gray"},
)
plt.title(title)
plt.xlabel("Signal Input (dBm)")
plt.ylabel("Probe Signal (dBm)")
plt.show()