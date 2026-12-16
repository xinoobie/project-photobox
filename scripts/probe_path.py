import os
p='/d/PERCODINGAN AI/Xinoobie-Photobooth/scripts/full_after_d31.txt'
print('exists:', os.path.exists(p))
print('size:', os.path.getsize(p) if os.path.exists(p) else None)
print('cwd:', os.getcwd())
import time
time.sleep(1)
print('again exists:', os.path.exists(p))
