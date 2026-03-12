from datetime import date, datetime, timedelta


today = date.today()
if today.weekday() == 0:
    last_weekday = today - timedelta(days=3)
elif today.weekday() == 6:
    last_weekday = today - timedelta(days=2)
else:
    last_weekday = today - timedelta(days=1)
