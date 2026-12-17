可选的手动覆盖目录。FFmpeg 与 FFprobe 默认由 requirements.txt 中的 static-ffmpeg 依赖在首次运行时自动下载。
如果希望手动指定版本，请将同一套 FFmpeg 中的 ffmpeg.exe 和 ffprobe.exe 直接放在这个目录，程序会优先使用这里的文件。
如果两个程序已经加入系统 PATH，这个目录可以留空。
