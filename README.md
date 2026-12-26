# Restaurant Customer-Service Chatbot

A planned project for exploring customer-service automation for restaurants.

> **Implementation status:** this repository was empty at the time of review. It currently has no application source, workflow export, dependency manifest, tests, or deployment setup. This README documents the idea only; no chatbot or booking feature is available.

## Problem to explore

Restaurant staff may handle repeated questions about menu items, opening hours, and reservation requests. A future assistant could answer approved FAQs and collect reservation requests for staff confirmation.

## Proposed workflow

```mermaid
flowchart LR
    Guest[Guest message] --> Channel[Web chat or messaging channel]
    Channel --> Bot[Assistant service]
    Bot --> Menu[Approved menu and FAQ content]
    Bot -->|Reservation request| Staff[Staff confirmation]
    Bot -->|Answer or handoff| Guest
```

**Possible trigger:** a new guest message in a configured channel.

**Possible data flow:** accept the message, retrieve relevant approved restaurant information, draft a response, and route a reservation request to staff. A future version should not tell a guest that a booking is confirmed until staff or a booking system confirms it.

**AI and integrations:** no model, API, messaging platform, reservation system, or restaurant data is currently connected.

## Proposed next steps

1. Choose a single first channel and define its request contract.
2. Add a small, clearly labeled sample FAQ/menu dataset.
3. Implement a deterministic response and handoff path before adding an LLM.
4. Add tests for unavailable information, failed integrations, and booking confirmation.
5. Add deployment and configuration instructions after the application can run locally.

## Running the project

There is no runnable implementation or test command yet.
