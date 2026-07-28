# Размещение Morning Coach на Koyeb

1. Убедитесь, что локальный экземпляр бота остановлен.
2. Загрузите проект в репозиторий GitHub с именем `morning-coach`. Не добавляйте
   `.env` и `credentials.json`.
3. Зарегистрируйтесь в Koyeb и нажмите **Create Web Service**.
4. Выберите **GitHub**, затем репозиторий `morning-coach`.
5. Выберите **Builder: Buildpack**.
6. Укажите команду запуска:

   ```text
   python app.py
   ```

7. Выберите **Free Instance**.
8. Добавьте в **Environment Variables** четыре секретные переменные:

   ```text
   BOT_TOKEN
   GOOGLE_SHEET_ID
   GOOGLE_CREDENTIALS_JSON
   ALLOWED_TELEGRAM_USER_ID
   ```

   `GOOGLE_CREDENTIALS_JSON` — полный JSON Service Account в одной переменной.
   `PORT` вручную не задавайте, если Koyeb создаёт его автоматически.

9. Нажмите **Deploy**, затем откройте **Logs**. Успешный запуск содержит:

   ```text
   Health server started
   Scheduler started
   Polling started
   ```

10. Откройте `https://АДРЕС-ПРИЛОЖЕНИЯ/health`. В ответ должен прийти JSON со
    статусом `ok`.

## Управление приложением

- Перезапуск: откройте сервис в Koyeb и выберите **Redeploy**.
- Логи: вкладка **Logs** в выбранном сервисе.
- Обновление: отправьте изменения в подключённую ветку GitHub; автоматический
  деплой запустится при включённом autodeploy. Иначе нажмите **Redeploy**.
- `TelegramConflictError` означает, что тот же токен уже используется вторым
  polling-процессом. Остановите локальный бот или другой облачный экземпляр,
  затем перезапустите сервис Koyeb. Одновременно должен работать ровно один
  экземпляр.
