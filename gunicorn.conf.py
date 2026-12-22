# Server sozlamasi: bir vaqtda bir nechta o'quvchiga xizmat qilish uchun.
# Gunicorn bu faylni avtomatik o'qiydi (Railway'da hech narsa o'zgartirish shart emas).
workers = 3      # 3 ta ishchi: bir vaqtda 3 ta so'rov
threads = 4      # har bir ishchi ichida 4 ta oqim (rasm va sahifalar parallel ochiladi)
timeout = 120    # og'ir ishlar (masalan, zahira nusxa) uzilib qolmasin
