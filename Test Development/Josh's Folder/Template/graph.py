import matplotlib.pyplot as plt

x = [1, 1, 1, 1, 1, 1, 1, 1, 2, 3, 4, 4, 4, 5, 5, 4, 4, 4]
y = [1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 3, 4, 4]
z = [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1, -1, -1, -1]
a = [1, 1, 1, -1, -1, -1, 1, 1, 1, 1, 1, -1, 1, -1, 1, -1, 1, -1]
b = [1, -1, -2, -3, -4, -4, -5, -5, -6, -5, -5, -4, -4, -4, -4, -4, -2, -2]

lst = [x, y, z]
labels = ['x', 'y', 'z']
lst2 = [a, b]
labels2 = ['tip', 'tilt']

plt.subplot(2, 1, 1)
for i in range(len(lst)):
    plt.plot(lst[i], label=labels[i])
plt.legend(loc='lower right')
plt.ylabel('micron')

plt.subplot(2, 1, 2)
for i in range(len(lst2)):
    plt.plot(lst2[i], label=labels2[i])
plt.legend(loc='lower right')
plt.ylabel('uDeg')
plt.xlabel('Time (s)')

plt.show()