import customtkinter as ctk
import sounddevice as sd
import numpy as np
import aubio
import math
import queue

# --- CONSTANTS & MAPPINGS ---
WESTERN_NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
CARNATIC_SWARAS = ["Sa", "R1", "R2 / G1", "G2 / R3", "G3", "M1", "M2", "Pa", "D1", "D2 / N1", "N2 / D3", "N3"]

class TunerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # --- APP CONFIGURATION ---
        self.title("Violin Swara Tuner")
        self.geometry("500x450")
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        # --- AUDIO STATE VARIABLES ---
        self.is_listening = False
        self.stream = None
        self.pitch_detector = None
        self.data_queue = queue.Queue() # Thread-safe queue for GUI updates

        # --- UI LAYOUT ---
        self.build_ui()
        
        # Start the GUI update loop
        self.update_gui_from_queue()

    def build_ui(self):
        # 1. Device Selection
        self.device_label = ctk.CTkLabel(self, text="Select Microphone:")
        self.device_label.pack(pady=(20, 5))
        
        self.input_devices = self.get_input_devices()
        self.device_combo = ctk.CTkComboBox(self, values=list(self.input_devices.values()), width=300)
        self.device_combo.pack(pady=5)
        if self.input_devices:
            self.device_combo.set(list(self.input_devices.values())[0])

        # 2. Mode Selection (Western vs Carnatic)
        self.mode_label = ctk.CTkLabel(self, text="Select Mode:")
        self.mode_label.pack(pady=(15, 5))
        
        self.mode_var = ctk.StringVar(value="Carnatic")
        self.mode_switch = ctk.CTkSegmentedButton(self, values=["Western", "Carnatic"], variable=self.mode_var)
        self.mode_switch.pack(pady=5)

        # 3. Shruti (Sa) Selection
        self.shruti_label = ctk.CTkLabel(self, text="Select Base Pitch (Sa):")
        self.shruti_label.pack(pady=(15, 5))
        
        self.shruti_combo = ctk.CTkComboBox(self, values=WESTERN_NOTES, width=100)
        self.shruti_combo.pack(pady=5)
        self.shruti_combo.set("C") 

        # 4. Main Display Area
        self.display_frame = ctk.CTkFrame(self, width=400, height=120)
        self.display_frame.pack(pady=20, padx=20, fill="both", expand=True)

        self.note_label = ctk.CTkLabel(self.display_frame, text="--", font=("Helvetica", 60, "bold"))
        self.note_label.pack(expand=True)

        self.hz_label = ctk.CTkLabel(self.display_frame, text="0.00 Hz", font=("Helvetica", 16))
        self.hz_label.pack(pady=(0, 10))

        # 5. Start/Stop Button
        self.toggle_btn = ctk.CTkButton(self, text="Start Listening", command=self.toggle_listening, font=("Helvetica", 16, "bold"), height=40)
        self.toggle_btn.pack(pady=20)

    def get_input_devices(self):
        devices = sd.query_devices()
        input_devs = {}
        for i, dev in enumerate(devices):
            if dev['max_input_channels'] > 0:
                input_devs[i] = f"[{i}] {dev['name']}"
        return input_devs

    def toggle_listening(self):
        if self.is_listening:
            self.stop_audio()
        else:
            self.start_audio()

    def start_audio(self):
        selected_device_string = self.device_combo.get()
        device_id = int(selected_device_string.split("]")[0].replace("[", ""))
        
        device_info = sd.query_devices(device_id)
        samplerate = int(device_info['default_samplerate'])
        if samplerate == 0: 
            samplerate = 44100
        
        # Using 'default' pitch method as requested
        buffer_size = 2048
        self.pitch_detector = aubio.pitch("default", buffer_size, buffer_size // 2, samplerate)
        self.pitch_detector.set_unit("Hz")
        self.pitch_detector.set_silence(-90) # Ultra-sensitive for Bluetooth mics

        try:
            self.stream = sd.InputStream(
                device=device_id, channels=1, samplerate=samplerate, 
                blocksize=buffer_size // 2, callback=self.audio_callback
            )
            self.stream.start()
            self.is_listening = True
            self.toggle_btn.configure(text="Stop Listening", fg_color="red", hover_color="darkred")
            print(f"--- Listening successfully at {samplerate}Hz ---")
        except Exception as e:
            self.note_label.configure(text="Error!")
            print(f"Audio Error: {e}")

    def stop_audio(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()
        self.is_listening = False
        self.toggle_btn.configure(text="Start Listening", fg_color=["#3a7ebf", "#1f538d"])
        self.note_label.configure(text="--")
        self.hz_label.configure(text="0.00 Hz")

    def audio_callback(self, indata, frames, time, status):
        """Processes live audio chunks."""
        if status:
            print(status)
            
        # FIX: Flatten the 2D array from the microphone into a 1D float32 array
        samples = indata[:, 0].astype(np.float32)
        
        # Get the pitch
        pitch = self.pitch_detector(samples)[0]
        
        # Send raw readings to your terminal console so you can see it working live
        print(f"Live Audio Pitch: {pitch:.2f} Hz")
        
        # Violin range check (G string is ~196Hz)
        if 190 < pitch < 3000:
            self.process_pitch(pitch)
        else:
            self.data_queue.put({"hz": 0, "note": "--"})

    def process_pitch(self, frequency):
        """Calculates Western or Carnatic mapping."""
        # Calculate MIDI note numbers based on log scale
        midi_note = round(12 * math.log2(frequency / 440.0) + 69)
        note_index = midi_note % 12
        western_note = WESTERN_NOTES[note_index]

        current_mode = self.mode_var.get()
        if current_mode == "Western":
            display_text = western_note
        else:
            sa_note = self.shruti_combo.get()
            sa_index = WESTERN_NOTES.index(sa_note)
            interval = (note_index - sa_index) % 12
            display_text = CARNATIC_SWARAS[interval]

        # Push to screen update queue
        self.data_queue.put({"hz": frequency, "note": display_text})

    def update_gui_from_queue(self):
        """Updates the desktop screen safely without freezing."""
        latest_data = None
        try:
            while True:
                latest_data = self.data_queue.get_nowait()
        except queue.Empty:
            pass

        if latest_data:
            if latest_data["hz"] > 0:
                self.note_label.configure(text=latest_data["note"])
                self.hz_label.configure(text=f"{latest_data['hz']:.1f} Hz")
            else:
                self.note_label.configure(text="--")
                self.hz_label.configure(text="0.00 Hz")

        # Repeat update check every 50 milliseconds
        self.after(50, self.update_gui_from_queue)

if __name__ == "__main__":
    app = TunerApp()
    app.mainloop()