param(
    [string]$TextFile = "",
    [string]$OutFile = "",
    [string]$Voice = "",
    [int]$Rate = 0,
    [int]$Volume = 100,
    [switch]$ListVoices
)

Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer

if ($ListVoices) {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    foreach ($v in $s.GetInstalledVoices()) {
        if ($v.Enabled) {
            Write-Output ($v.VoiceInfo.Name + "|" + $v.VoiceInfo.Culture.Name)
        }
    }
    $s.Dispose()
    exit 0
}

if (-not $TextFile -or -not $OutFile) {
    Write-Error "TextFile and OutFile are required"
    exit 2
}

if ($Voice -and $Voice -ne "") {
    try { $s.SelectVoice($Voice) } catch { }
}
if ($Rate -lt -10) { $Rate = -10 }
if ($Rate -gt 10) { $Rate = 10 }
if ($Volume -lt 0) { $Volume = 0 }
if ($Volume -gt 100) { $Volume = 100 }
$s.Rate = $Rate
$s.Volume = $Volume

$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
    16000,
    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono
)
$s.SetOutputToWaveFile($OutFile, $fmt)
$text = [System.IO.File]::ReadAllText($TextFile, [System.Text.Encoding]::UTF8)
$s.Speak($text)
$s.SetOutputToNull()
$s.Dispose()
