Set-Location "c:\Users\lincoln\Documents\Rent Management System\Backend"
& .\venv\Scripts\python.exe -X utf8 manage.py test rentals.tests.PlatformTestCase.test_mpesa_form_explains_when_tenant_has_no_payable_tenancy rentals.tests.PlatformTestCase.test_mpesa_tenancy_dropdown_lists_only_tenancies_with_outstanding_rent rentals.tests.PlatformTestCase.test_mpesa_callback_creates_payment_once --parallel 1 -v 2 > "c:\Users\lincoln\Documents\Rent Management System\mpesa_test_output.txt" 2>&1
Write-Output "DONE"
