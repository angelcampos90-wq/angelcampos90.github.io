import pandas as pd
import os

file_path = r"../DATAWEB MILLWAUKEE.xlsx"

try:
    df = pd.read_excel(file_path, header=None) # Read without header to see raw positions
    print("File loaded successfully.")
    print(f"Shape: {df.shape}")
    print("First 5 rows:")
    print(df.head(10))
    
    # Check specific columns mentioned (indices are 0-based, so D=3, G=6, H=7, K=10)
    print("\nColumns check:")
    print("Col D (index 3) sample:", df.iloc[0:5, 3].tolist())
    print("Col G (index 6) sample:", df.iloc[0:5, 6].tolist())
    print("Col H (index 7) sample:", df.iloc[0:5, 7].tolist())
    print("Col K (index 10) sample:", df.iloc[0:5, 10].tolist())

except Exception as e:
    print(f"Error reading file: {e}")
