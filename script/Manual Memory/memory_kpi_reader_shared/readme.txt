To run the tool, make sure you have python3 installed, then check the following:
1. connect phone to PC via USB cable
2. make sure device is recognized in adb
3. (if possible) get root permission from adb

Launch camera on the device, then run this in commandline:
python memory_kpi_reader.py

Then follow the print message in the terminal to proceed to get memory reading.

You may use -c option to list processes that you want to measure for RAM (if not by default filter by "camera").

Please always check here for latest script: https://drive.google.com/drive/u/0/folders/1J_5TU9KxX4hwoZBx30lvjxnofhvhI5M7

-----------------------------------------

Updated 10/27/2025:
Update parsing for dmabuf_dump due to:
1. Some buffer name has special character which makes parsing the buffer name incorrectly, update script to adapt to it.
2. On some new MTK products, dmabuf_dump has new column "exporter".

Updated 09/09/2025:
Add dmabuf buffer name to shared_memory.csv

Updated 06/27/2025:
Require wait 10 min after device boot up then measure free RAM at idle
Add 60s wait time after execute kill-all and then measure free RAM at idle

Updated 05/01/2025:
Add function to detect memory leak in a continuous test for more than 30s (longer the better).
If leak is detected, it will print warning message on the screen.

Updated 03/18/2025:
Add one more time kill-all when measure device free RAM to follow platform script.
Other minor change for free device RAM measurement.

Updated 03/17/2025:
Skip the first few samples in RAM data collected till
we have data collected for all processes that use RAM in
dmabuf, to avoid wrong peak RAM usage reported in preview
only test due to first samples not corrected by recalculating
using dmabuf.

Updated 12/12/2024:
Added measurement for free device RAM (normalized MemAvailable):
python memory_kpi_reader.py -f
