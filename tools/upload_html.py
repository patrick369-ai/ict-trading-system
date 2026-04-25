import sys

if len(sys.argv) < 2:
    print("Please provide the path to the HTML file.")
    sys.exit(1)

html_path = sys.argv[1]
try:
    with open(html_path, "rb") as f:
        print(f"MEDIA:{html_path}")
except Exception as e:
    print(f"Error reading file: {e}")
