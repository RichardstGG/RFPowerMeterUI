<div align="center">

<img src="packaging/rfpowermeter.svg" width="96" alt="">

# RFPowerMeter

**用瀏覽器查看、測量、錄製 USB 射頻功率計 RF-Power-Meter-V5.0 的功率**

[![下載](https://img.shields.io/badge/下載-最新版本-ff8c1a)](https://github.com/RichardstGG/RFPowerMeter/releases/latest)
![平台](https://img.shields.io/badge/平台-Windows%20%7C%20Linux-333)
[![Build](https://github.com/RichardstGG/RFPowerMeter/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/RichardstGG/RFPowerMeter/actions/workflows/build.yml)

[English](README.md) | 繁體中文

[功能](#功能) • [安裝](#安裝) • [快速上手](#快速上手) • [常見問題](#常見問題)

</div>

![即時波形：兩個脈衝、標記、區段和換算後的功率](docs/images/live.zh-TW.png)

RFPowerMeter 是 RF-Power-Meter-V5.0 的非官方軟體，可以取代原廠程式。
插上功率計、執行程式，瀏覽器就會打開讀數畫面，同一個網路上的其他裝置也能開啟。

## 功能

- **即時波形**：每格 10 us 到 500 ms，可設定觸發、刻度和垂直位置
- **換算實際功率**：填入衰減器和饋線損耗，直接顯示 dBm 和 W、mW、uW 或 nW
- **標記與區段**：量兩點之間的時間，或找出一段範圍內的最高功率
- **錄製**：把數小時到數天的資料存到硬碟，可往回捲動，最細放大到 100 us
- **容量上限**：可選 100 KB 到 10 GB，超過時先刪除最早的資料
- **匯出 CSV**：匯出畫面上的曲線
- **自訂版面**：拖拉區塊之間的分隔線就能調整大小
- **繁體中文與英文介面**：按右上角的按鈕切換

### 回頭看發生了什麼事

按下**開始錄製**，主圖表就會顯示錄製的曲線。用區段框住每次發射，就能看到它的最高功率。

![五分鐘的錄製曲線：三次發射，以及兩個區段的最高功率](docs/images/record.zh-TW.png)

<sub>截圖中的訊號為模擬訊號。</sub>

### 使用範例：功率計接樹莓派，在自己的電腦上看

把接好功率計的樹莓派留在發射機旁邊，就能用同一個區域網路上的電腦、平板或手機查看功率。

```mermaid
flowchart LR
  TX[發射機] --> ATT[衰減器] --> M[射頻功率計]
  M -- USB --> PI[樹莓派<br>執行 RFPowerMeter]
  PI -- 區域網路 --> PC[電腦上的瀏覽器]
```

在樹莓派上執行（AppImage 不支援樹莓派，請用原始碼）：

```sh
sudo apt install git python3-serial
git clone https://github.com/RichardstGG/RFPowerMeter.git
cd RFPowerMeter
python3 -m rfpm --no-browser
```

接著在電腦上開啟 `http://raspberrypi.local:8080/`。如果打不開，改用樹莓派的 IP，在樹莓派上執行 `hostname -I` 就能查到。

- 錄製資料存在樹莓派上，關掉瀏覽器也會繼續錄。請依 SD 卡的空間選擇容量上限。
- 想在關閉 SSH 連線後繼續執行，請改用 `nohup python3 -m rfpm --no-browser &` 啟動。
- 程式沒有密碼，請只在信任的網路上使用。

## 安裝

### Windows 10 / 11

1. 到[最新版本](https://github.com/RichardstGG/RFPowerMeter/releases/latest)下載 `RFPowerMeter-…-windows-x64.exe`。
2. 雙擊執行。程式沒有數位簽章，如果 SmartScreen 跳出警告，請選「其他資訊」→「仍要執行」。
3. 如果防火牆詢問，只有想用其他裝置開啟畫面時，才需要允許私人網路。

### Linux（x86_64）

適用於 Debian 12、Ubuntu 22.04 或更新的版本。

1. 讓你的帳號可以使用序列埠。只需要做一次，完成後登出再登入：

   ```sh
   sudo usermod -aG dialout $USER
   ```

2. 到[最新版本](https://github.com/RichardstGG/RFPowerMeter/releases/latest)下載 `RFPowerMeter-…-linux-x86_64.AppImage`，在終端機執行：

   ```sh
   chmod +x RFPowerMeter-*.AppImage
   ./RFPowerMeter-*.AppImage
   ```

   按 `Ctrl+C` 結束程式。

<details>
<summary><b>從原始碼執行</b>（需要 Python 3.9 以上）</summary>

```sh
git clone https://github.com/RichardstGG/RFPowerMeter.git
cd RFPowerMeter
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m rfpm
```

Windows：

```bat
py -m pip install -r requirements.txt
py -m rfpm
```

</details>

## 快速上手

> [!WARNING]
> 輸入功率不可超過功率計的上限。測量發射機時，請使用合適的衰減器。

1. 插上功率計並執行 RFPowerMeter，瀏覽器會打開 <http://localhost:8080/>。
2. 在**參數設定**填入訊號頻率，按**寫入**。
3. 如果功率計前面有衰減器或較長的饋線，在**換算功率**上方填入損耗。
4. 直接看功率，或按**開始錄製**。

| 想做什麼 | 怎麼做 |
|---|---|
| 定住畫面 | 按**暫停**，按**繼續**恢復 |
| 量兩點之間的時間 | 按 **+ 標記**，再拖拉圖表上的線 |
| 找一段範圍內的最高功率 | 按 **+ 區段**，再拖拉兩側邊界 |
| 看之前錄的曲線 | 在圖表上滾動滑鼠滾輪，或拖拉下方滑條 |
| 縮放錄製的曲線 | 調整「錄製」區塊的**時間範圍** |
| 重設最大和最小值 | 按**清除** |

<details>
<summary><b>命令列選項</b></summary>

| 選項 | 說明 |
|---|---|
| `--host 127.0.0.1` | 只允許本機開啟 |
| `--port 9000` | 指定連接埠（預設從 8080 開始找第一個可用的） |
| `--serial COM5` | 指定序列埠，不自動尋找功率計 |
| `--no-browser` | 不自動打開瀏覽器 |

</details>

## 常見問題

<details>
<summary><b>找不到功率計</b></summary>

檢查 USB 線，按**重新整理**，選擇標示「功率計」的連接埠，再按**連線**。
在 Linux 看到「Permission denied」，表示帳號還沒加入 `dialout` 群組，或加入後還沒重新登入。

</details>

<details>
<summary><b>雙擊執行 AppImage 後，要怎麼結束？</b></summary>

雙擊執行時，程式會在背景運作，不會出現視窗。要結束的話，在終端機執行 `pkill -f 'RFPowerMeter.*AppImage'`。
如果只是關掉了網頁，再雙擊一次 AppImage，就會打開正在執行的那個頁面。

</details>

<details>
<summary><b>可以用手機或其他電腦開啟嗎？</b></summary>

可以，在同一個網路上開啟 `http://<接功率計那台電腦的 IP>:8080/`。
這個程式沒有密碼，能開啟畫面的人都能更改功率計設定和錄製上限，而調低上限可能會刪除錄製資料。
在不信任的網路上，請加上 `--host 127.0.0.1` 執行。

</details>

<details>
<summary><b>為什麼錄製曲線有虛線，或漏掉短脈衝？</b></summary>

在最高取樣率下，功率計大約每 150 ms 才送出 1 ms 的資料，中間收不到任何數據。
虛線代表的就是這段時間。時間範圍在 500 ms 以上時，各點會用實線相連。

</details>

<details>
<summary><b>區段會顯示最高點的頻率嗎？</b></summary>

不會。功率計測量的是功率隨時間的變化，不測量頻率。**參數設定**裡的頻率是你填入的設定值，不是測量結果。

</details>

<details>
<summary><b>錄製的資料存在哪裡？</b></summary>

在接功率計那台電腦的家目錄，資料夾名稱是 `rfpm-records`。想用試算表處理，可以把畫面上的部分匯出成 CSV。
重新啟動程式後不會自動繼續錄製，請再按一次**開始錄製**。

</details>

<details>
<summary><b>哪些環境測試過？</b></summary>

Linux 上的原始碼版和 AppImage 都已用真的功率計測試過。Windows 程式有自動測試，但還沒接過真的功率計。
樹莓派的用法還沒在實機上試過，歡迎[回報使用狀況](https://github.com/RichardstGG/RFPowerMeter/issues)。

</details>

## 開發

通訊協定、錄製格式、測試與打包方式：[docs/development.md](docs/development.md)（英文）。
問題回報與建議：[Issues](https://github.com/RichardstGG/RFPowerMeter/issues)。

## 授權

Copyright 2026 RichardstGG。本專案採用 [Apache License 2.0](LICENSE) 授權。
下載版另外包含 Python、pySerial 等軟體，授權內容可從程式頁面右上角的**授權資訊**查看。
