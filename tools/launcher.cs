// PulseHUD · Python版 —— 固定启动器（根目录 PulseHUD.exe）
//
// 作用：只负责拉起 程序\PulseHUD.exe。
// 目录约定（与 C# 版一致）：
//   根目录\PulseHUD.exe  固定启动器，日常更新不需要换；
//   程序\                           作者更新区：核心程序 exe + 字体\ 等，发更新包只替换这个文件夹；
//   用户数据\                       用户区：配置 / 整体预设 / 音乐 / 报告，更新时绝不覆盖。
//
// 编译（tools\build_exe.py 会自动调用）：
//   csc.exe /nologo /target:winexe /codepage:65001 /optimize+ ^
//       /out:PulseHUD.exe tools\launcher.cs /r:System.Windows.Forms.dll

using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Windows.Forms;

internal static class Program
{
    private const string AppName = "PulseHUD";
    private const string ProgramFolder = "程序";

    [STAThread]
    private static int Main(string[] args)
    {
        string baseDir = AppDomain.CurrentDomain.BaseDirectory;
        string target = Path.Combine(Path.Combine(baseDir, ProgramFolder), AppName + ".exe");
        if (!File.Exists(target))
        {
            MessageBox.Show(
                "未找到 " + ProgramFolder + "\\" + AppName + ".exe\n请确认「" + ProgramFolder + "」文件夹完整",
                GameTitle(), MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        try
        {
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = target;
            psi.WorkingDirectory = baseDir;
            psi.UseShellExecute = false;
            if (args != null && args.Length > 0)
            {
                StringBuilder sb = new StringBuilder();
                foreach (string a in args)
                {
                    if (sb.Length > 0) sb.Append(' ');
                    sb.Append('"').Append((a ?? string.Empty).Replace("\"", "\\\"")).Append('"');
                }
                psi.Arguments = sb.ToString();
            }
            Process.Start(psi);
            return 0;
        }
        catch (Exception ex)
        {
            MessageBox.Show("启动失败：" + ex.Message, GameTitle(), MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    private static string GameTitle()
    {
        return "PulseHUD · 启动失败";
    }
}