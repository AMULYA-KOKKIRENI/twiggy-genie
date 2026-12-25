\# Twiggy Genie – Architecture



\## 1. System Overview



Twiggy Genie is a food-ordering application consisting of three main components:



1\. Twiggy Commerce API

2\. Twiggy MCP Server

3\. Genie Web Assistant



The application allows users to search for restaurants and dishes, apply food preferences, manage carts, and place and track orders.



\## 2. Architecture Diagram



```text

&#x20;       User / AI Assistant

&#x20;               |

&#x20;       +-------+-------+

&#x20;       |               |

&#x20;  Web Interface    MCP Client

&#x20;       |               |

&#x20;       +-------+-------+

&#x20;               |

&#x20;       Twiggy Application

&#x20;               |

&#x20;       +-------+--------+

&#x20;       |                |

&#x20;  Commerce API      MCP Server

&#x20;       |                |

&#x20;       +-------+--------+

&#x20;               |

&#x20;      Application Logic

&#x20;               |

&#x20;      Dataset (JSON/CSV)

```



\## 3. Main Components



\### Commerce API

Implemented using FastAPI. It handles restaurant search, menu retrieval, cart operations, checkout, order placement, tracking and cancellation.



\### MCP Server

Implemented using FastMCP with Streamable HTTP transport. It exposes eight tools:



\- search\_restaurants

\- get\_menu

\- add\_to\_cart

\- view\_cart

\- preview\_order

\- place\_order

\- track\_order

\- cancel\_order



\### Genie Web Assistant

A web interface implemented using HTML, CSS and JavaScript. Users can interact with Genie using natural language and manage their food orders.



\## 4. Data Model



The application uses JSON and CSV datasets for restaurant and dish information.



Main application entities:



\- User: stores user identity, authentication token and food preferences.

\- Restaurant: stores restaurant information.

\- Dish: stores menu item information and food attributes.

\- Cart: stores selected dishes and quantities.

\- Order: stores order details and status.

\- Confirmation: stores temporary checkout confirmation information.



\## 5. Authentication and Safety



\- Bearer-token authentication is used for protected operations.

\- Dietary and allergen restrictions are validated in application logic.

\- Confirmation IDs are single-use.

\- Confirmation IDs expire after five minutes and are associated with the user and cart.



\## 6. Technology Stack



\- Python

\- FastAPI

\- FastMCP

\- HTML

\- CSS

\- JavaScript

\- JSON and CSV

\- Pytest



\## 7. Design Trade-offs



\### In-memory application state

The current implementation uses in-memory state instead of a persistent database. This keeps the prototype simple but means user, cart and order state can be lost when the application restarts.



\### Dataset-based catalogue

Restaurant and dish information is loaded from local datasets. This makes the prototype easy to run and test.



\### Application-level safety checks

Dietary and allergen restrictions are checked in application code rather than relying only on AI-generated responses.



\## 8. Current Limitations



\- Persistent database is not implemented.

\- Application state is not durable across restarts.

\- The application is deployed on Render using the free tier.

\- Application state is in-memory and may be lost after a restart.

\- Free-tier hosting may sleep after inactivity.

