# 업무폰 앱(출결 문자) APK 만들기 - Gradle 없이 JDK + Android SDK 빌드 도구만 사용
# 결과: phone-app\출결문자.apk
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot

# --- 도구 찾기 ---
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
$bt  = Join-Path $sdk 'build-tools\34.0.0'
$jar = Join-Path $sdk 'platforms\android-34\android.jar'
if (-not (Test-Path $jar)) { throw "Android SDK(android-34)가 없어요: $sdk" }
$jdk = if ($env:JAVA_HOME) { $env:JAVA_HOME } else { Join-Path $env:LOCALAPPDATA 'Programs\jdk17' }
if (-not (Test-Path "$jdk\bin\javac.exe")) { $jdk = $null }
if (-not $jdk) { throw "JDK 17이 없어요" }
$env:JAVA_HOME = $jdk
$javac = Join-Path $jdk 'bin\javac.exe'
$keytool = Join-Path $jdk 'bin\keytool.exe'

# --- 깨끗한 빌드 폴더 ---
$out = Join-Path $here 'build'
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Force "$out\classes", "$out\dex" | Out-Null

Write-Host '1/5 매니페스트 묶기'
& "$bt\aapt2.exe" link -o "$out\base.apk" -I $jar --manifest "$here\AndroidManifest.xml"
if ($LASTEXITCODE) { throw 'aapt2 실패' }

Write-Host '2/5 자바 컴파일'
$srcs = Get-ChildItem "$here\src" -Recurse -Filter *.java | ForEach-Object { $_.FullName }
& $javac --release 8 -nowarn -encoding UTF-8 -classpath $jar -d "$out\classes" @srcs
if ($LASTEXITCODE) { throw 'javac 실패' }

Write-Host '3/5 dex 만들기'
$classes = Get-ChildItem "$out\classes" -Recurse -Filter *.class | ForEach-Object { $_.FullName }
& "$bt\d8.bat" --release --min-api 26 --lib $jar --output "$out\dex" @classes
if ($LASTEXITCODE) { throw 'd8 실패' }

Write-Host '4/5 APK 합치고 정렬'
python -I -c "import shutil,sys,zipfile; shutil.copy(sys.argv[1], sys.argv[2]); z=zipfile.ZipFile(sys.argv[2],'a',zipfile.ZIP_DEFLATED); z.write(sys.argv[3],'classes.dex'); z.close()" "$out\base.apk" "$out\unsigned.apk" "$out\dex\classes.dex"
& "$bt\zipalign.exe" -f 4 "$out\unsigned.apk" "$out\aligned.apk"
if ($LASTEXITCODE) { throw 'zipalign 실패' }

Write-Host '5/5 서명'
# 서명 열쇠: 한 번 만들고 계속 같은 것 사용 (바뀌면 폰에서 지우고 다시 깔아야 함)
$ksDir = Join-Path $here 'keystore'
$ks = Join-Path $ksDir 'attendsms.jks'
$pwFile = Join-Path $ksDir 'password.txt'
if (-not (Test-Path $ks)) {
    New-Item -ItemType Directory -Force $ksDir | Out-Null
    $pw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 20 | ForEach-Object { [char]$_ })
    Set-Content -Path $pwFile -Value $pw -Encoding ascii -NoNewline
    & $keytool -genkeypair -keystore $ks -storepass $pw -keypass $pw -alias attendsms -keyalg RSA -keysize 2048 -validity 10000 -dname 'CN=AttendSMS' | Out-Null
}
$pw = (Get-Content $pwFile -Raw).Trim()
$apk = Join-Path $here '출결문자.apk'
& "$bt\apksigner.bat" sign --ks $ks --ks-pass "pass:$pw" --out $apk "$out\aligned.apk"
if ($LASTEXITCODE) { throw 'apksigner 실패' }
& "$bt\apksigner.bat" verify $apk
if ($LASTEXITCODE) { throw '서명 확인 실패' }
Write-Host "완료: $apk"

# PC 출결 프로그램이 업무폰에 나눠 줄 수 있게 release 폴더에 판 번호와 같이 둔다 (깃에 올라감)
[xml]$mf = Get-Content "$here\AndroidManifest.xml" -Raw -Encoding UTF8
$ns = 'http://schemas.android.com/apk/res/android'
$code = [int]$mf.manifest.GetAttribute('versionCode', $ns)
$vname = $mf.manifest.GetAttribute('versionName', $ns)
$rel = Join-Path $here 'release'
New-Item -ItemType Directory -Force $rel | Out-Null
Copy-Item $apk (Join-Path $rel 'attendsms.apk') -Force
[IO.File]::WriteAllText((Join-Path $rel 'version.json'), "{`"code`": $code, `"name`": `"$vname`"}", (New-Object Text.UTF8Encoding $false))
Write-Host "release 폴더에 판 $vname ($code) 넣음"