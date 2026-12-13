# Complaints and deliveries: how it works today

Fictional notes on an invented company's complaints and deliveries. This is the process as it runs now, before any improvements.

## From complaint to message

A customer who is unhappy with a delivery calls or emails customer service. Customer service staff work in the CRM system, where they manage the customer record. The CRM also keeps the interaction history: every contact is logged there. Managing the record triggers an update of that history.

Once the complaint is in the customer record, it goes to the service that processes feedback. That service sends a notification to the notification service, a separate application that sends messages. Sending is subject to the service contract: the customer gets an answer within the agreed response time.

## From message to delivery

The message reads the open order in order management and starts delivery scheduling there. Order management is the central application for orders. It stores three kinds of data: the open order, the shipping status and the return record.

Order management delivers three business capabilities:
- **fast delivery**, with scheduling deliveries as its function;
- **accurate invoicing**, with invoice generation as its function;
- **transparent tracking**, with tracking shipments.

Scheduling a delivery reads the open order and updates the shipping status. A scheduled delivery starts shipment tracking. Tracking keeps the return record up to date and triggers invoicing.

## Out the door

A tracked shipment is handed over to the carrier integration. The integration sends the shipping confirmation to the customer.
