Set-Location "c:\Users\lincoln\Documents\Rent Management System\Backend"
& .\venv\Scripts\python.exe -X utf8 manage.py test rentals --parallel 1 -v 1 --noinput > "c:\Users\lincoln\Documents\Rent Management System\test_output.txt" 2> "c:\Users\lincoln\Documents\Rent Management System\test_err.txt"
Write-Output "DONE"
