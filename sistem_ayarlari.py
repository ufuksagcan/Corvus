"""Windows ayarları, ekrana dokunmadan: Bluetooth, Wi-Fi, ses düzeyi, ekran parlaklığı, karanlık mod.

Ayarlar sayfasını açıp anahtara tıklamak yavaş ve kırılgandı (açık bir anahtara tıklamak onu kapatır, sayfa
düzeni Windows sürümüne göre değişir). Burada her ayar doğrudan sistem arayüzüyle değiştirilir; yönetici izni
gerekmez:
  Bluetooth, Wi-Fi : Windows.Devices.Radios (Windows Ayarlar'daki anahtarla aynı arayüz)
  Ses düzeyi       : Core Audio (IAudioEndpointVolume)
  Parlaklık        : WMI WmiMonitorBrightnessMethods (yalnızca dizüstü ve dahili ekranlar)
  Karanlık mod     : HKCU\\...\\Themes\\Personalize kayıt değerleri
Komutlar Windows PowerShell 5.1 ile çalışır (WinRT türleri PowerShell 7'de yüklenemiyor).
"""
import re
import subprocess

AYARLAR = {"bluetooth", "wifi", "ses", "parlaklik", "karanlik_mod"}
_ADLAR = {"bluetooth": "Bluetooth", "wifi": "Wi-Fi", "ses": "Ses düzeyi", "parlaklik": "Ekran parlaklığı",
          "karanlik_mod": "Karanlık mod"}

_RADYO = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
[Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioAccessStatus, Windows.System.Devices, ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioState, Windows.System.Devices, ContentType=WindowsRuntime] | Out-Null
Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$r = $radios | Where-Object { $_.Kind -eq '__TUR__' } | Select-Object -First 1
if (-not $r) { Write-Output 'YOK'; exit }
if ('__DURUM__' -ne '') {
    $s = Await ($r.SetStateAsync('__DURUM__')) ([Windows.Devices.Radios.RadioAccessStatus])
    if ($s -ne 'Allowed') { Write-Output "IZIN:$s"; exit }
    Start-Sleep -Milliseconds 400
}
Write-Output $r.State
"""

_SES = r"""
Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
    int f(); int g(); int h(); int i();
    int SetMasterVolumeLevelScalar(float fLevel, System.Guid pguidEventContext);
    int j();
    int GetMasterVolumeLevelScalar(out float pfLevel);
    int k(); int l(); int m(); int n();
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, System.Guid pguidEventContext);
    int GetMute(out bool pbMute);
}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { int Activate(ref System.Guid id, int clsCtx, int activationParams, out IAudioEndpointVolume aev); }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int f(); int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject { }
public class Ses {
    static IAudioEndpointVolume Vol() {
        var enumerator = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator;
        IMMDevice dev = null;
        Marshal.ThrowExceptionForHR(enumerator.GetDefaultAudioEndpoint(0, 1, out dev));
        IAudioEndpointVolume epv = null;
        var epvid = typeof(IAudioEndpointVolume).GUID;
        Marshal.ThrowExceptionForHR(dev.Activate(ref epvid, 23, 0, out epv));
        return epv;
    }
    public static float Duzey { get { float v = -1; Marshal.ThrowExceptionForHR(Vol().GetMasterVolumeLevelScalar(out v)); return v; }
                                set { Marshal.ThrowExceptionForHR(Vol().SetMasterVolumeLevelScalar(value, System.Guid.Empty)); } }
    public static bool Sessiz { get { bool m = false; Marshal.ThrowExceptionForHR(Vol().GetMute(out m)); return m; }
                                set { Marshal.ThrowExceptionForHR(Vol().SetMute(value, System.Guid.Empty)); } }
}
'@
__KOMUT__
Write-Output ("{0}|{1}" -f [math]::Round([Ses]::Duzey * 100), [Ses]::Sessiz)
"""

_PARLAKLIK = r"""
$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $m) { Write-Output 'YOK'; exit }
if (__HEDEF__ -ge 0) {
    Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | Select-Object -First 1 |
        Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout = 1; Brightness = [byte]__HEDEF__} | Out-Null
    Start-Sleep -Milliseconds 300
    $m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | Select-Object -First 1
}
Write-Output $m.CurrentBrightness
"""

_TEMA = r"""
$k = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'
if ('__DEGER__' -ne '') {
    Set-ItemProperty -Path $k -Name AppsUseLightTheme -Value __DEGER__ -Type DWord
    Set-ItemProperty -Path $k -Name SystemUsesLightTheme -Value __DEGER__ -Type DWord
}
Write-Output (Get-ItemProperty -Path $k -Name AppsUseLightTheme).AppsUseLightTheme
"""


def _powershell(betik: str, zaman: int = 25) -> str:
    sonuc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-Command", betik], capture_output=True, text=True, timeout=zaman,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    cikti = (sonuc.stdout or "").strip().splitlines()
    if sonuc.returncode != 0 and not cikti:
        hata = (sonuc.stderr or "").strip().splitlines()
        raise RuntimeError(hata[0] if hata else f"PowerShell çıkış kodu {sonuc.returncode}")
    return cikti[-1].strip() if cikti else ""


# ---------------------------------------------------------------- değerlerin yorumu
_AC = re.compile(r"^(aç|ac|on|açık|acik|true|1|evet|etkin\w*|aktif\w*|koyu|karanlık|karanlik)$")
_KAPAT = re.compile(r"^(kapat|off|kapalı|kapali|false|0|hayır|devre dışı|pasif\w*|açık tema|acik tema|aydınlık|light)$")
_ARTIR = re.compile(r"^(artır|artir|arttır|yükselt|yukselt|aç biraz|daha|\+|up)$")
_AZALT = re.compile(r"^(azalt|düşür|dusur|kıs|kis|-|down)$")


def _yuzde(deger: str) -> int | None:
    m = re.search(r"\d{1,3}", deger)
    return max(0, min(100, int(m.group()))) if m else None


def yorumla(ayar: str, deger: str) -> tuple[str, int | None]:
    """(eylem, sayı): eylem 'durum' | 'ac' | 'kapat' | 'ayarla' | 'artir' | 'azalt'."""
    d = (deger or "").strip().lower().replace("%", " ").strip()
    if not d or d in ("durum", "nedir", "kaç", "kac", "?"):
        return "durum", None
    if ayar in ("ses", "parlaklik") and _yuzde(d) is not None and not re.search(r"artır|azalt|yükselt|düşür|kıs", d):
        return "ayarla", _yuzde(d)
    if _ARTIR.match(d) or re.search(r"artır|arttır|yükselt", d):
        return "artir", _yuzde(d)
    if _AZALT.match(d) or re.search(r"azalt|düşür|kıs", d):
        return "azalt", _yuzde(d)
    if _KAPAT.match(d) or "kapat" in d or "sessiz" in d:
        return "kapat", None
    if _AC.match(d) or d.startswith("aç"):
        return "ac", None
    return "?", None


# ---------------------------------------------------------------- ayarlar
def _radyo(tur: str, eylem: str) -> str:
    ad = _ADLAR["bluetooth" if tur == "Bluetooth" else "wifi"]
    hedef = {"ac": "On", "kapat": "Off", "durum": ""}.get(eylem)
    if hedef is None:
        return f"{ad} için 'aç', 'kapat' ya da 'durum' kullanılır."
    once = _powershell(_RADYO.replace("__TUR__", tur).replace("__DURUM__", ""))
    if once == "YOK":
        return f"Bu bilgisayarda {ad} donanımı bulunamadı."
    if not hedef:
        return f"{ad} şu an {'açık' if once == 'On' else 'kapalı'}."
    if once == hedef:
        return f"{ad} zaten {'açık' if hedef == 'On' else 'kapalı'}; bir şey değiştirmedim."
    sonra = _powershell(_RADYO.replace("__TUR__", tur).replace("__DURUM__", hedef))
    if sonra.startswith("IZIN"):
        return f"{ad} değiştirilemedi: Windows izin vermedi ({sonra[5:]}). Gizlilik ayarlarında 'Radyolar' iznini kontrol et."
    if sonra != hedef:
        return f"{ad} {'açılamadı' if hedef == 'On' else 'kapatılamadı'}; şu anki durum: {'açık' if sonra == 'On' else 'kapalı'}."
    return f"{ad} {'açıldı' if hedef == 'On' else 'kapatıldı'}."


def _ses(eylem: str, sayi: int | None) -> str:
    komut = {
        "durum": "",
        "ayarla": f"[Ses]::Sessiz = $false; [Ses]::Duzey = {sayi or 0} / 100",
        "artir": f"[Ses]::Sessiz = $false; [Ses]::Duzey = [math]::Min(1, [Ses]::Duzey + {sayi or 10} / 100)",
        "azalt": f"[Ses]::Duzey = [math]::Max(0, [Ses]::Duzey - {sayi or 10} / 100)",
        "kapat": "[Ses]::Sessiz = $true",
        "ac": "[Ses]::Sessiz = $false",
    }.get(eylem)
    if komut is None:
        return "Ses için yüzde (ör. 40), 'artır', 'azalt', 'kapat' (sessiz) ya da 'aç' kullanılır."
    duzey, sessiz = _powershell(_SES.replace("__KOMUT__", komut)).split("|")
    durum = f"Ses düzeyi %{duzey}" + (" (sessizde)" if sessiz.strip().lower() == "true" else "")
    return durum + "." if eylem == "durum" else f"Tamam. {durum}."


def _parlaklik(eylem: str, sayi: int | None) -> str:
    if eylem not in ("durum", "ayarla", "artir", "azalt"):
        return "Parlaklık için yüzde (ör. 70), 'artır' ya da 'azalt' kullanılır."
    simdi = _powershell(_PARLAKLIK.replace("__HEDEF__", "-1"))
    if simdi == "YOK":
        return ("Bu ekranın parlaklığı yazılımla ayarlanamıyor (harici monitörlerde yalnızca monitörün kendi "
                "düğmeleriyle değişir).")
    if eylem == "durum":
        return f"Ekran parlaklığı %{simdi}."
    hedef = sayi if eylem == "ayarla" else int(simdi) + (sayi or 20) * (1 if eylem == "artir" else -1)
    sonra = _powershell(_PARLAKLIK.replace("__HEDEF__", str(max(0, min(100, hedef)))))
    return f"Ekran parlaklığı %{simdi} → %{sonra}."


def _tema(eylem: str) -> str:
    deger = {"ac": "0", "kapat": "1", "durum": ""}.get(eylem)  # AppsUseLightTheme: 0 = karanlık
    if deger is None:
        return "Karanlık mod için 'aç', 'kapat' ya da 'durum' kullanılır."
    sonuc = _powershell(_TEMA.replace("__DEGER__", deger))
    karanlik = sonuc == "0"
    if eylem == "durum":
        return f"Karanlık mod {'açık' if karanlik else 'kapalı (açık tema)'}."
    return f"Karanlık mod {'açıldı' if karanlik else 'kapatıldı, açık temaya geçildi'}."


def ayarla(ayar: str, deger: str = "") -> str:
    ayar = ayar_adi(ayar)
    if not ayar:
        return ("Bu ayarı doğrudan değiştiremiyorum; desteklenenler: Bluetooth, Wi-Fi, ses düzeyi, ekran parlaklığı, "
                "karanlık mod. Diğer ayarlar için Ayarlar sayfasını açıp ekrandan yapabilirim.")
    eylem, sayi = yorumla(ayar, deger)
    if ayar == "bluetooth":
        return _radyo("Bluetooth", eylem)
    if ayar == "wifi":
        return _radyo("WiFi", eylem)
    if ayar == "ses":
        return _ses(eylem, sayi)
    if ayar == "parlaklik":
        return _parlaklik(eylem, sayi)
    return _tema(eylem)


_AYAR_ESANLAM = [("bluetooth", r"bluetooth|blutut|bluetuth"), ("wifi", r"wi-?fi|wireless|kablosuz|vay ?fay"),
                 ("karanlik_mod", r"karanl[ıi]k|koyu (tema|mod)|dark|açık tema|aydınlık tema|tema"),
                 ("parlaklik", r"parlakl|brightness"), ("ses", r"\bses|volume|sessiz")]


def ayar_adi(ayar: str) -> str:
    k = (ayar or "").strip().lower().replace("İ", "i")
    if k in AYARLAR:
        return k
    return next((ad for ad, desen in _AYAR_ESANLAM if re.search(desen, k)), "")
