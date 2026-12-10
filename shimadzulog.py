import csv
import os
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
import serial


# ======================t===================================
# ユーザー設定
# =========================================================

# デバイスマネージャーで確認したCOMポート
SERIAL_PORT = "COM3"

# MSE-2600の通信速度
BAUDRATE = 9600

# CSVを保存するフォルダ
LOG_DIR = Path("mse2600_logs")

# 保存間隔
# 2.0秒ごとに1点保存 = 0.5 Hz
RECORD_INTERVAL = 2.0

# グラフに表示する最大点数
# 1800点 × 2秒 = 約1時間分
MAX_POINTS = 1800

# 保存5点ごとにグラフ更新
# 2秒 × 5点 = 約10秒ごと
PLOT_UPDATE_INTERVAL = 5

# 10点ごとにCSVをflush
CSV_FLUSH_INTERVAL = 10

# 60点ごとにディスクへ強制書き込み
CSV_FSYNC_INTERVAL = 60

# 10点ごとにターミナルへ表示
CONSOLE_PRINT_INTERVAL = 10

# シリアル通信のタイムアウト
SERIAL_TIMEOUT = 1.0


# =========================================================
# グラフ設定
# =========================================================

# 縦軸を固定
FIX_Y_LIMIT = True

# 10^-11 ～ 10^-7 Pa·m³/s
Y_MIN = 1e-11
Y_MAX = 1e-6

Y_TICKS = [
    1e-11,
    1e-10,
    1e-9,
    1e-8,
    1e-7,
    1e-6,
]


# =========================================================
# MSE-2600のコード定義
# =========================================================

MODE_NAMES = {
    " ": "STANDBY",
    "T": "TEST",
    "C": "CALIBRATION",
}

PRESSURE_UNIT_NAMES = {
    "P": "Pa",
    "%": "%",
}

LEAK_UNIT_NAMES = {
    "P": "Pa_m3_s",
    "p": "Pa_m3_s",
    "T": "Torr_L_s",
    "t": "Torr_L_s",
    "M": "mbar_L_s",
    "m": "mbar_L_s",
    "A": "atm_cc_s",
    "a": "atm_cc_s",
}

JUDGMENT_NAMES = {
    " ": "",
    "G": "GOOD",
    "M": "NG2",
    "N": "NG1",
    "E": "ERROR",
}

PROCESS_NAMES = {
    " ": "STARTING",
    "W": "TEST_READY",
    "R": "ROUGHING",
    "G": "GROSS_TEST",
    "F": "FINE_TEST",
    "J": "JUDGMENT_HOLD",
    "V": "VENTING",
    "P": "PEAK_ADJUSTMENT",
    "B": "BACKGROUND_CHECK",
    "Q": "SENSITIVITY_RESULT",
}


# =========================================================
# 数値変換
# =========================================================

def parse_float_safely(value: str):
    """
    文字列をfloatへ変換する。

    正常例:
        1.01E-10
        9.95E-11

    数値に変換できない場合はNoneを返す。
    """

    try:
        return float(value)

    except (TypeError, ValueError):
        return None


def parse_integer_safely(value: str):
    """
    圧力データを整数へ変換する。

    正常例:
        '6000' -> 6000
        '   0' -> 0

    数値に変換できない場合はNoneを返す。
    """

    try:
        return int(value.strip())

    except (TypeError, ValueError):
        return None


# =========================================================
# MSE-2600データ解析
# =========================================================

def parse_mse2600_line(raw_line: str):
    """
    MSE-2600のDLS.22s形式を解析する。

    例:
        T     0PPGF1.01E-10

    文字位置:
        1       モード
        2～3    空白
        4～7    テストポート圧力
        8       圧力単位
        9       リークレート単位
        10      判定
        11      動作状態
        12～19  リークレート

    正常に解析できない場合はNoneを返す。
    """

    # 先頭の空白は情報を持つため、strip()は使わない
    line = raw_line.rstrip("\r\n")

    # 通常は19文字＋CR
    if len(line) < 19:
        return None

    # 余分な文字がある場合でも最初の19文字だけ使用
    line = line[:19]

    mode_code = line[0]

    pressure_text = line[3:7]
    pressure_unit_code = line[7]

    leak_unit_code = line[8]

    judgment_code = line[9]
    process_code = line[10]

    leak_rate_text = line[11:19]

    pressure = parse_integer_safely(
        pressure_text
    )

    leak_rate = parse_float_safely(
        leak_rate_text
    )

    pressure_unit = PRESSURE_UNIT_NAMES.get(
        pressure_unit_code,
        pressure_unit_code,
    )

    leak_rate_unit = LEAK_UNIT_NAMES.get(
        leak_unit_code,
        leak_unit_code,
    )

    return {
        "mode": MODE_NAMES.get(
            mode_code,
            f"UNKNOWN_{mode_code}",
        ),
        "mode_code": mode_code,

        "pressure": pressure,
        "pressure_text": pressure_text,
        "pressure_unit": pressure_unit,
        "pressure_unit_code": pressure_unit_code,

        "leak_rate": leak_rate,
        "leak_rate_text": leak_rate_text,
        "leak_rate_unit": leak_rate_unit,
        "leak_unit_code": leak_unit_code,

        # 単位コードが小文字の場合はZERO有効
        "zero_active": leak_unit_code.islower(),

        "judgment": JUDGMENT_NAMES.get(
            judgment_code,
            f"UNKNOWN_{judgment_code}",
        ),
        "judgment_code": judgment_code,

        "process": PROCESS_NAMES.get(
            process_code,
            f"UNKNOWN_{process_code}",
        ),
        "process_code": process_code,

        "raw_line": line,
    }


# =========================================================
# 実行ごとに新しいCSVを作成
# =========================================================

def open_numbered_csv():
    """
    プログラムを実行するたびに新しいCSVを作成する。

    同じ日のファイル名:
        mse2600_log_20260710_1.csv
        mse2600_log_20260710_2.csv
        mse2600_log_20260710_3.csv

    既存ファイルへの追記や上書きは行わない。
    """

    LOG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    date_text = datetime.now().strftime(
        "%Y%m%d"
    )

    file_number = 1

    while True:
        filename = (
            LOG_DIR
            / f"mse2600_log_{date_text}_{file_number}.csv"
        )

        try:
            # xモード:
            # 同じ名前のファイルが存在するとエラーになる
            csv_file = open(
                filename,
                mode="x",
                newline="",
                encoding="utf-8-sig",
            )

            break

        except FileExistsError:
            file_number += 1

    writer = csv.writer(csv_file)

    writer.writerow([
        "pc_datetime",
        "elapsed_s",

        "mode",
        "mode_code",

        "test_port_pressure",
        "pressure_unit",

        "leak_rate",
        "leak_rate_unit",

        "zero_active",

        "judgment",
        "judgment_code",

        "process",
        "process_code",

        "raw_line",
    ])

    csv_file.flush()

    return csv_file, writer, filename


# =========================================================
# リアルタイムグラフ準備
# =========================================================

def setup_plot():
    """
    リアルタイムリークレートグラフを準備する。

    縦軸:
        対数軸
        10^-11 ～ 10^-7 Pa·m³/s
    """

    plt.ion()

    fig, ax = plt.subplots(
        figsize=(11, 6),
    )

    leak_plot, = ax.plot(
        [],
        [],
        marker="o",
        markersize=3,
        linestyle="-",
    )

    ax.set_title(
        "MSE-2600 Real-time Leak Rate "
        "(10⁻¹¹–10⁻⁷ Pa·m³/s)"
    )

    ax.set_xlabel(
        "Elapsed time [s]"
    )

    ax.set_ylabel(
        "Leak rate [Pa·m³/s]"
    )

    ax.set_yscale("log")

    if FIX_Y_LIMIT:
        ax.set_ylim(
            Y_MIN,
            Y_MAX,
        )

        ax.set_yticks(
            Y_TICKS
        )

    ax.grid(
        True,
        which="both",
    )

    fig.tight_layout()

    return fig, ax, leak_plot


# =========================================================
# グラフ更新
# =========================================================

def update_plot(
    fig,
    ax,
    leak_plot,
    elapsed_times,
    leak_rates,
):
    """
    現在保存されているデータでグラフを更新する。
    """

    # グラフを閉じてもCSV記録は続ける
    if not plt.fignum_exists(fig.number):
        return

    leak_plot.set_data(
        list(elapsed_times),
        list(leak_rates),
    )

    # 常にログスケールを維持
    ax.set_yscale("log")

    if FIX_Y_LIMIT:
        ax.set_ylim(
            Y_MIN,
            Y_MAX,
        )

        ax.set_yticks(
            Y_TICKS
        )

    # 横軸範囲をデータに合わせて更新
    ax.relim()

    ax.autoscale_view(
        scalex=True,
        scaley=not FIX_Y_LIMIT,
    )

    plt.pause(0.01)


# =========================================================
# メイン処理
# =========================================================

def main():
    ser = None
    csv_file = None

    try:
        # -------------------------------------------------
        # シリアルポートを開く
        # -------------------------------------------------

        ser = serial.Serial(
            port=SERIAL_PORT,
            baudrate=BAUDRATE,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=SERIAL_TIMEOUT,
            xonxoff=False,
            rtscts=False,
            dsrdtr=False,
        )

        # シリアルバッファに残っている古いデータを削除
        ser.reset_input_buffer()

        print(
            f"{SERIAL_PORT} に接続しました。"
        )

        print(
            "MSE-2600 DLS.22sデータを受信します。"
        )

        print(
            f"{RECORD_INTERVAL:.1f}秒ごとに、"
            "最新のデータを1点保存します。"
        )

        print(
            f"グラフ縦軸: "
            f"{Y_MIN:.0E} ～ {Y_MAX:.0E} Pa·m³/s"
        )

        print(
            "終了するには Ctrl + C を押してください。"
        )

        print()

        # -------------------------------------------------
        # 新しいCSVを作成
        # -------------------------------------------------

        (
            csv_file,
            writer,
            csv_filename,
        ) = open_numbered_csv()

        print(
            "CSV保存先:"
        )

        print(
            csv_filename.resolve()
        )

        print()

        # -------------------------------------------------
        # グラフデータ保存用
        # -------------------------------------------------

        elapsed_times = deque(
            maxlen=MAX_POINTS
        )

        graph_leak_rates = deque(
            maxlen=MAX_POINTS
        )

        fig, ax, leak_plot = setup_plot()

        # -------------------------------------------------
        # 時間管理
        # -------------------------------------------------

        measurement_start = time.monotonic()

        next_record_time = (
            measurement_start
            + RECORD_INTERVAL
        )

        # -------------------------------------------------
        # カウンター
        # -------------------------------------------------

        saved_count = 0
        valid_plot_count = 0
        wait_count = 0
        incomplete_count = 0

        # -------------------------------------------------
        # 最新の受信データ
        # -------------------------------------------------

        latest_record = None
        latest_received_time = None

        # =================================================
        # 測定ループ
        # =================================================

        while True:
            # ---------------------------------------------
            # MSE-2600から送られる高速データを常時受信
            # ---------------------------------------------

            raw_bytes = ser.read_until(
                b"\r"
            )

            # データを受信できなかった場合
            if not raw_bytes:
                wait_count += 1

                # 毎回表示すると多すぎるため30回に1回
                if wait_count % 30 == 0:
                    print(
                        "MSE-2600のデータ待ち..."
                    )

                # グラフ操作を維持
                if plt.fignum_exists(fig.number):
                    plt.pause(0.001)

                continue

            wait_count = 0

            # CRで終了していない不完全データは無視
            if not raw_bytes.endswith(b"\r"):
                incomplete_count += 1

                if incomplete_count % 20 == 0:
                    print(
                        "不完全なデータを無視しました: "
                        f"{raw_bytes!r}"
                    )

                continue

            # ASCII文字列へ変換
            raw_line = raw_bytes.decode(
                "ascii",
                errors="ignore",
            ).rstrip("\r\n")

            # MSE-2600形式を解析
            parsed_record = parse_mse2600_line(
                raw_line
            )

            if parsed_record is None:
                incomplete_count += 1

                if incomplete_count % 20 == 0:
                    print(
                        "解析できないデータを無視しました: "
                        f"{raw_line!r}"
                    )

                continue

            # 最新データとして保持
            latest_record = parsed_record
            latest_received_time = time.monotonic()

            current_time = time.monotonic()

            # ---------------------------------------------
            # 2秒ごとに最新データを保存
            # ---------------------------------------------

            if current_time >= next_record_time:

                # 通信停止後に古いデータを繰り返し保存しない
                record_is_recent = (
                    latest_received_time is not None
                    and
                    current_time - latest_received_time
                    <= 1.0
                )

                if (
                    latest_record is not None
                    and record_is_recent
                ):
                    now = datetime.now()

                    elapsed_time = (
                        current_time
                        - measurement_start
                    )

                    # -------------------------------------
                    # CSVへ1行保存
                    # -------------------------------------

                    writer.writerow([
                        now.isoformat(
                            timespec="milliseconds"
                        ),

                        f"{elapsed_time:.3f}",

                        latest_record["mode"],
                        latest_record["mode_code"],

                        latest_record["pressure"],
                        latest_record["pressure_unit"],

                        latest_record["leak_rate"],
                        latest_record["leak_rate_unit"],

                        latest_record["zero_active"],

                        latest_record["judgment"],
                        latest_record["judgment_code"],

                        latest_record["process"],
                        latest_record["process_code"],

                        latest_record["raw_line"],
                    ])

                    saved_count += 1

                    # -------------------------------------
                    # 定期的にCSVを保存
                    # -------------------------------------

                    if (
                        saved_count
                        % CSV_FLUSH_INTERVAL
                        == 0
                    ):
                        csv_file.flush()

                    # -------------------------------------
                    # 定期的に物理ディスクへ書き込み
                    # -------------------------------------

                    if (
                        saved_count
                        % CSV_FSYNC_INTERVAL
                        == 0
                    ):
                        csv_file.flush()

                        os.fsync(
                            csv_file.fileno()
                        )

                    # -------------------------------------
                    # ターミナル表示
                    # -------------------------------------

                    if (
                        saved_count
                        % CONSOLE_PRINT_INTERVAL
                        == 0
                    ):
                        print(
                            f"[{now.strftime('%H:%M:%S')}] "
                            f"leak="
                            f"{latest_record['leak_rate']} "
                            f"{latest_record['leak_rate_unit']}, "
                            f"pressure="
                            f"{latest_record['pressure']} "
                            f"{latest_record['pressure_unit']}, "
                            f"process="
                            f"{latest_record['process']}, "
                            f"judgment="
                            f"{latest_record['judgment']}"
                        )

                    # -------------------------------------
                    # グラフ用データ追加
                    # -------------------------------------

                    leak_rate = latest_record[
                        "leak_rate"
                    ]

                    # 対数軸では0以下を表示できない
                    if (
                        leak_rate is not None
                        and leak_rate > 0
                    ):
                        elapsed_times.append(
                            elapsed_time
                        )

                        graph_leak_rates.append(
                            leak_rate
                        )

                        valid_plot_count += 1

                        # 指定回数ごとにグラフ更新
                        if (
                            valid_plot_count
                            % PLOT_UPDATE_INTERVAL
                            == 0
                        ):
                            update_plot(
                                fig=fig,
                                ax=ax,
                                leak_plot=leak_plot,
                                elapsed_times=elapsed_times,
                                leak_rates=graph_leak_rates,
                            )

                # -----------------------------------------
                # 次回保存時刻
                # -----------------------------------------

                next_record_time += RECORD_INTERVAL

                # PCが一時停止した場合の時間ずれ対策
                if next_record_time <= current_time:
                    next_record_time = (
                        current_time
                        + RECORD_INTERVAL
                    )

            # グラフウィンドウを操作可能な状態に保つ
            if plt.fignum_exists(fig.number):
                plt.pause(0.001)


    # =====================================================
    # シリアル通信エラー
    # =====================================================

    except serial.SerialException as error:
        print()
        print(
            "シリアル接続エラー:"
        )

        print(error)

        print(
            "COM番号、USB-RS232アダプター、"
            "RS-232ケーブル、Tera Termが"
            "開いたままになっていないか確認してください。"
        )


    # =====================================================
    # Ctrl+Cによる停止
    # =====================================================

    except KeyboardInterrupt:
        print()
        print(
            "測定を停止しました。"
        )


    # =====================================================
    # その他のエラー
    # =====================================================

    except Exception as error:
        print()
        print(
            "予期しないエラーが発生しました:"
        )

        print(
            type(error).__name__,
            error,
        )


    # =====================================================
    # 終了処理
    # =====================================================

    finally:
        # CSVを安全に閉じる
        try:
            if csv_file is not None:
                csv_file.flush()

                os.fsync(
                    csv_file.fileno()
                )

                csv_file.close()

                print(
                    "CSVファイルを保存しました。"
                )

        except Exception as error:
            print(
                "CSV終了処理中にエラーが発生しました:"
            )

            print(error)

        # シリアルポートを閉じる
        try:
            if (
                ser is not None
                and ser.is_open
            ):
                ser.close()

                print(
                    "シリアルポートを閉じました。"
                )

        except Exception as error:
            print(
                "シリアルポート終了処理中に"
                "エラーが発生しました:"
            )

            print(error)


# =========================================================
# プログラム開始
# =========================================================

if __name__ == "__main__":
    main()