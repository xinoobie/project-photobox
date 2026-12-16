import os
p1 = "/d/PERCODINGAN AI/Xinoobie-Photobooth/scripts/full_after_d31.txt"
p2 = "D:/PERCODINGAN AI/Xinoobie-Photobooth/scripts/full_after_d31.txt"
p3 = r"D:\PERCODINGAN AI\Xinoobie-Photobooth\scripts\full_after_d31.txt"
print("p1 exists:", os.path.exists(p1))
print("p2 exists:", os.path.exists(p2))
print("p3 exists:", os.path.exists(p3))
print("cwd:", os.getcwd())
import glob
print("glob p1:", glob.glob(p1))
print("glob scripts/full_after:", glob.glob("scripts/full_after*"))
print("ls scripts:", sorted(os.listdir("scripts")))
