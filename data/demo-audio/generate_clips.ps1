# Generates the four synthetic voice clips with the Windows built-in voices (System.Speech).
# No real voice and no personal data: the texts are in clips.json. 16 kHz, 16-bit mono WAV.
# Run from the repo root:  powershell -ExecutionPolicy Bypass -File data/demo-audio/generate_clips.ps1
Add-Type -AssemblyName System.Speech
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$clips = Get-Content -Raw -Encoding UTF8 (Join-Path $here 'clips.json') | ConvertFrom-Json
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($clip in $clips) {
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $synth.SelectVoice($clip.voice)
    $synth.Rate = 0
    $synth.SetOutputToWaveFile((Join-Path $here $clip.file), $format)
    $synth.Speak($clip.text)
    $synth.Dispose()
    Write-Output "wrote $($clip.file)"
}
