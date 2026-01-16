import pandas as pd
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D

# Load and clean the data
df = pd.read_csv('h1.csv', sep=';')
df.columns = df.columns.str.strip()  # Clean column names

# Plot
fig = plt.figure(figsize=(10, 6))
ax = fig.add_subplot(111, projection='3d')
sc = ax.scatter(df['x'], df['y'], df['z'], c=df['cw'], cmap='viridis')
plt.colorbar(sc, label='cw value')
ax.set_title('3D Distribution of cw around Vehicle')
ax.set_xlabel('x [mm]')
ax.set_ylabel('y [mm]')
ax.set_zlabel('z [mm]')
plt.show()