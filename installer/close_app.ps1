# Kurulumdan önce, YALNIZ bu kurulumun klasöründeki program kapatılır (aynı adlı başka kopyalara
# dokunulmaz). PyInstaller tek dosyalık exe iki süreçtir: pencereli Python süreci + penceresiz
# başlatıcı. Restart Manager penceresiz başlatıcıyı kapatamaz ("Kurulum yardımcısı uygulamaları
# kapatamadı"). Bu yardımcı:
#   1) programın GÖRÜNÜR BÜTÜN üst düzey pencerelerine her saniye WM_CLOSE gönderir (yalnız
#      "ana pencere"ye değil: önde yardımcı bir pencere ya da açık bir uyarı kutusu varsa ana
#      pencere ancak o kapanınca kapanır) — program kapanış olayında durumunu kaydeder;
#   2) 20 sn içinde kapanmazsa önce yalnız Python sürecini (başlatıcının çocuğu) sonlandırır ve
#      başlatıcının geçici _MEI klasörünü silip kendiliğinden çıkmasını bekler; en son kalanları
#      sonlandırır (başlatıcıyı doğrudan öldürmek _MEI klasörünü diskte bırakır).
#   check <exe>  -> çıkış 2: çalışıyor, 0: çalışmıyor
#   close <exe>  -> çıkış 0: kapandı / zaten kapalı, 1: kapatılamadı
param([string]$Mode, [string]$Target)
$ErrorActionPreference = 'SilentlyContinue'
$name = [IO.Path]::GetFileName($Target)
# NOT: tek öğeli sonuç işlev dönüşünde tek nesneye açılır ve CimInstance'ın .Count'u boş gelir;
# bu yüzden sayım her yerde @(Get-Own).Count ile yapılır.
function Get-Own {
    @(Get-CimInstance Win32_Process -Filter ("Name='" + $name.Replace("'", "''") + "'") |
      Where-Object { $_.ExecutablePath -and ($_.ExecutablePath -ieq $Target) })
}
function Wait-Gone([int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (@(Get-Own).Count -eq 0) { return $true }
        Start-Sleep -Milliseconds 300
    }
    return (@(Get-Own).Count -eq 0)
}
$own = @(Get-Own)
if ($Mode -eq 'check') { if ($own.Count -gt 0) { exit 2 } else { exit 0 } }
if ($own.Count -eq 0) { exit 0 }

Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public static class AppCloser {
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc cb, IntPtr l);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
    public static int CloseWindows(uint[] pids) {
        var set = new HashSet<uint>(pids);
        int n = 0;
        EnumWindows(delegate (IntPtr h, IntPtr l) {
            uint p;
            GetWindowThreadProcessId(h, out p);
            if (set.Contains(p) && IsWindowVisible(h)) { PostMessage(h, 0x0010, IntPtr.Zero, IntPtr.Zero); n++; }
            return true;
        }, IntPtr.Zero);
        return n;
    }
}
"@

# 1) kibar kapatma: her saniye görünür bütün pencerelere WM_CLOSE (en çok 20 sn)
$deadline = (Get-Date).AddSeconds(20)
while ((Get-Date) -lt $deadline) {
    $cur = @(Get-Own)
    if ($cur.Count -eq 0) { exit 0 }
    [void][AppCloser]::CloseWindows([uint32[]]@($cur | ForEach-Object { [uint32]$_.ProcessId }))
    if (Wait-Gone 1) { exit 0 }
}
# 2) zorla: önce çocuklar (Python süreci), başlatıcı _MEI'yi temizleyip çıksın; sonra kalanlar
$cur = @(Get-Own)
$ids = @($cur | ForEach-Object { $_.ProcessId })
foreach ($p in @($cur | Where-Object { $ids -contains $_.ParentProcessId })) { Stop-Process -Id $p.ProcessId -Force }
if (Wait-Gone 5) { exit 0 }
foreach ($p in @(Get-Own)) { Stop-Process -Id $p.ProcessId -Force }
if (Wait-Gone 3) { exit 0 } else { exit 1 }
