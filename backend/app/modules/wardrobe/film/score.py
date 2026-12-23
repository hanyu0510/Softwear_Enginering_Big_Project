"""Original 120 BPM instrumental. All percussion and notes are synthesized offline."""
import wave

import numpy as np

RATE = 44100
TAU = np.pi*2


def score(path, seconds):
    rng = np.random.default_rng(424)
    mix = np.zeros((seconds*RATE, 2), dtype=np.float32)

    def time(length):
        return np.arange(round(length*RATE))/RATE

    def place(at, sound, pan=0.0):
        start = round(RATE*at)
        size = min(len(sound), len(mix)-start)
        if size > 0:
            mix[start:start+size] += sound[:size, None]*np.sqrt([1-pan, 1+pan])

    def note(start, midi, length, volume, pan=0.0, bright=False):
        t = time(length)
        phase = TAU*440*2**((midi-69)/12)*t
        envelope = (1-np.exp(-t*240))*np.minimum(1, (length-t)*21)
        tone = np.sin(phase+.45*np.sin(phase*2)*np.exp(-10*t))
        if bright:
            tone += .39*np.sin(phase*2.005)+.2*np.sin(phase*3.01)
        sound = volume*tone*envelope*np.exp(-(5.6 if bright else 1.7)*t)
        place(start, sound, pan)
        if bright:
            place(start+.375, sound*.24, -pan)
            place(start+.75, sound*.10, pan)

    # Bass roots and electric piano voicings.
    chords = [(41, (57, 60, 64, 67)), (40, (55, 59, 62, 67)),
              (38, (53, 57, 60, 64)), (43, (55, 57, 60, 64))]
    last = seconds // 2 - 1
    for bar in range(last + 1):
        at = bar*2
        root, chord = chords[bar%4]
        for offset, duration, gain in [(0, .8, .051), (.87, .4, .037), (1.43, .47, .05)]:
            if bar == last and offset:
                break
            for j, key in enumerate(chord):
                note(at+offset+.014*j, key, 1.9 if bar == last else duration, gain, j*.33-.5)
        for off, step, dur in [(0, 0, .37), (.76, 12, .16), (1., 0, .27), (1.63, 7, .24)]:
            if not bar or (bar == last and off):
                break
            note(at+off, root+step, dur, .205)
        melody = [
            [(0, 76), (.38, 79), (.76, 81), (1.5, 72)],
            [(.25, 71), (.5, 74), (1, 79), (1.37, 76)],
            [(0, 77), (.5, 76), (.76, 72), (1.25, 69), (1.5, 72)],
            [(.25, 74), (.75, 72), (1., 71), (1.5, 67)],
        ][bar%4]
        if bar in (4, 10):
            melody = [(0, 72), (.25, 76), (.5, 79), (1.25, 81)]
        if bar == last:
            melody = [(0, 72), (.12, 76), (.24, 79), (.36, 84)]
        for j, (off, midi) in enumerate(melody):
            note(at+off, midi, .85, .091, (-1)**j*.26, True)

    for beat in range(last*4+1):
        at = beat/2
        if beat%2 == 0 or beat in (11, 19, 25, 41, 47):
            t = time(.43)
            kick = np.sin(TAU*(51*t+2.1*(1-np.exp(-51*t))))*np.exp(-12*t)
            place(at, kick*.43)
        if beat >= 5 and beat%2:
            t = time(.21)
            clap = np.diff(rng.standard_normal(len(t)+1))
            place(at, (.05*clap+.062*np.sin(TAU*184*t))*np.exp(-22*t))
        if 3 < beat < last*4:
            for off, amp in [(0, .012), (.256, .034)]:
                t = time(.09)
                place(at+off, amp*np.diff(rng.standard_normal(len(t)+1))*np.exp(-50*t), .3)
    cuts = [3, 6.5, 9.5]
    if seconds > 26:
        cuts.extend([14.5, 17, 19, 21.5])
    for at in cuts + [seconds-n for n in (13, 11, 9, 7, 5, 2)]:
        t = time(.46)
        swoosh = np.convolve(rng.standard_normal(len(t)), np.ones(15)/15, "same")
        place(at-.35, swoosh*np.sin(t*np.pi/.46)**3*.13)
        note(at, 84 if at%2 else 79, .4, .05, .22, True)
    mix[-RATE:] *= np.linspace(1, 0, RATE)[:, None]
    with wave.open(str(path), "wb") as f:
        f.setparams((2, 2, RATE, 0, "NONE", "NONE"))
        for offset in range(0, len(mix), RATE):
            audio = np.tanh(1.5*mix[offset:offset+RATE])*.88
            f.writeframes((audio*32767).astype("<i2").tobytes())
