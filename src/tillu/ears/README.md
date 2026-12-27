# The wake word detector

| File | What it is | Terms |
|---|---|---|
| `melspectrogram.onnx`, `embedding.onnx` | Google's [speech embedding](https://arxiv.org/abs/2002.01322), as converted by [openWakeWord](https://github.com/dscripka/openWakeWord) | Apache-2.0 |
| `tillu.npz` | A small network trained for this project to notice "Tillu" | Non-commercial use only |

`tillu.npz` learned from about 950 synthetic [Piper](https://github.com/rhasspy/piper) voices. Most come from recordings
under CC BY 4.0 (LibriTTS-R, VCTK, IndicVoices-R), but the largest group, LibriTTS-R, was made from Piper's "lessac" voice,
which has terms of its own. A few come from recordings that may not be used commercially (L2-ARCTIC and the Hindi voices) or
that have their own terms too (IndicTTS), so the file as a whole is not for commercial use. The other speech it learned from
is [LibriSpeech](https://www.openslr.org/12) and [FLEURS](https://huggingface.co/datasets/google/fleurs), both CC BY 4.0.

## A detector that anyone may use

Two were trained on 522 and 560 voices with free licences only. They are not used, because they miss more names:

| Test | This one | 522 free voices | 560 free voices |
|---|---|---|---|
| 131 recordings with the name: heard and confirmed | 124 | 117 | 118 |
| 111 sentences that sound like it: ignored | 99 | 99 | 92 |
| 10.5 hours of ordinary speech: times it woke | 46 | 22 | not finished |

Most of the missed names are in a Hindi voice. What would help: free voices from India, and above all real recordings. If
you want to give yours, a few times "Tillu" and "Hey Tillu" in your usual voice and room is worth more than a hundred
synthetic ones.
