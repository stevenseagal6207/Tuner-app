import sounddevice as sd
import numpy as np

print(sd.query_devices())
# Look at the printout, find your BT mic's number, and put it below:
device_id = int(input("Enter the index number of your Bluetooth mic: "))

def callback(indata, frames, time, status):
    volume_norm = np.linalg.norm(indata) * 10
    print("|" * int(volume_norm)) # Prints a moving bar based on volume

print("Listening... Make some noise or talk into the mic!")
with sd.InputStream(device=device_id, channels=1, callback=callback):
    while True:
        pass