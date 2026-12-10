import os

print(str(bytes(str(os.listdir("/usr/bin")), "UTF-8")[:4000], "UTF-8"))