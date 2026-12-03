# ИИ-агент подбора жилья

Диалоговый агент для посуточной аренды: ведёт переписку с гостем, подбирает варианты,
считает стоимость и оформляет заявку. Плюс кабинет менеджера.

![Кабинет](docs/dashboard.png)

## Что делает

- Ведёт диалог в телеграме и веб-чате, уточняет даты, гостей, район
- Подбирает объекты по критериям и считает цену с учётом срока и доплат
- Оформляет заявку и передаёт менеджеру
- Кабинет: обзор, переписки, заявки, объекты и цены, каналы, инструкция боту
- Передача спорных вопросов человеку

## Стек

Python, FastAPI, SQLAlchemy, PostgreSQL/SQLite, Vue 3 + TypeScript + Vite, LLM API (OpenAI-совместимый), Docker, pytest.

## Как устроено

- `backend/app/agent/dialog.py` — логика диалога и состояние
- `backend/app/llm/client.py` — клиент LLM, ретраи и таймауты
- `backend/app/tools` — инструменты агента: подбор, расчёт цены, создание заявки
- `backend/app/api` — REST API кабинета
- `backend/migrations` — миграции схемы
- `frontend/src` — кабинет менеджера на Vue 3

## Запуск

```bash
cp backend/.env.example backend/.env   # база и ключ LLM
docker compose up --build
```

Или по отдельности:

```bash
cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload
cd frontend && npm install && npm run dev
```

## Тесты

81 тестовая функция: подбор, расчёт цены, инструменты агента, API.

```bash
cd backend && pytest
```

## Статус

Личный проект, демонстрация агентного подхода. Коммерческих заказчиков не было.
