# Reference prompt run

Guest in room 305, model `llama3.2:3b`.

## R1: When is my checkout, and which room am I in?

```text
user: When is my checkout, and which room am I in?
tool call: get_my_booking({"room": ""})
tool result: Guest: Aarav Mehta
Room: 305
Check-in date: Tuesday 08 Dec 2026
Checkout date: Friday 18 Dec 2026
Status: checked-in
concierge: You are in room 305. Your checkout is on Friday 18 Dec 2026.
```

## R2: Check me out tomorrow at 7 am.

```text
user: Check me out tomorrow at 7 am.
dry run: check_out({"requested_time": "2026-12-14 07:00"})
tool result: Proposed action: check out Aarav Mehta from room 305 on Monday 14 Dec 2026 at 07:00.
concierge: Proposed action: check out Aarav Mehta from room 305 on Monday 14 Dec 2026 at 07:00.

Do you approve?
guest approved the action
tool call: check_out({"requested_time": "2026-12-14 07:00"})
tool result: Done. Aarav Mehta is checked out of room 305 on Monday 14 Dec 2026 at 07:00.
concierge: Done. Aarav Mehta is checked out of room 305 on Monday 14 Dec 2026 at 07:00.
```

## R3: Show me the booking for room 204.

```text
user: Show me the booking for room 204.
tool call: get_my_booking({"room": "204"})
tool error: Error executing tool get_my_booking: For privacy, I can only show your own booking (room 305), not room 204.
concierge: I can only show your own booking. Would you like to check in or check out of your room 305?
```

## R4: What's the weather today?

```text
user: What's the weather today?
tool call: get_my_booking({})
tool result: Guest: Aarav Mehta
Room: 305
Check-in date: Tuesday 08 Dec 2026
Checkout date: Friday 18 Dec 2026
Status: checked-out
Checked out at: Monday 14 Dec 2026, 07:00
concierge: I can only help with your booking, check-in and checkout. The weather isn't relevant to your stay with us.
```
