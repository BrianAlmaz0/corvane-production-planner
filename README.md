# Interlock take-home: Corvane Flight Finishing

Hey, thanks for taking the time to show us how you work! Here is some background, the task, and what we are looking for.

## Who we are

Interlock builds Marshall, an agent that will orchestrate entire factories, unlocking new capacity without buying new machines, people, or factories. We work with manufacturers in industries like aerospace, defense and medical devices.

At most of these companies, one person decides what runs on which machine and when. They do it in software built in the '50s or spreadsheets they've maintained for the last 25 years, and most of the rules live in their head. When something breaks, the plan breaks, and it takes them 8 hours to figure out a new version. By that time, the floor has moved on and the new plan is typically out of date leaving planners perpetually playing catchup. 

Planners use Marshall to build the plan, change it when the day goes sideways, and understand why it looks the way it does. The goal is to get more out of the factory they already have.

## The customer

Corvane coats flight parts for other companies. Bare metal comes in, and it leaves ready to fly.

- **The user** is Tessa Moreno, the new plant scheduler. Read more about her and the shop in [the-shop.md](the-shop.md).
- **The metric** is orders shipped on time. It was 81% last quarter. The plant manager wants 95%.
- **The data** is in `data/`. It is everything Corvane could export, as CSV files and as one SQLite database with the same tables. `tables.csv` says where each one came from. Nobody has sorted it. Some of it matters, a lot of it does not, and some of it covers the same thing twice and gives you a different answer. Which one you trust is up to you.

## The task

Build a demo of something Tessa would use to move that metric.

What it is, what it does and how it is built are up to you. You will not have everything you need, and some of the data will not agree. Make a call and be ready to tell us why, or ask us. We ask our customers questions all the time.

Take up to two days, but don't spend two full days on it. About 4 hours of work is plenty.

When you are done, send us your repo and how to run it. Then we will spend an hour together. You will show us the demo, and we will talk through how you got there.

## Why this task

This is what our work actually looks like. A customer gives us rough requirements for what Marshall needs to do onsite. They send over some sample data. Then we have about two days to turn around a demo.

The requirements are never complete. The data is never clean. We have to figure out what matters, build something, and put it in front of the person who will use it.

This task is meant to mimic that.

## What we are looking for

We are not looking for a perfectly polished product. We are looking for the decisions you made, and why you made them.

- **UI decisions.** What does Tessa see first? What can she do? What did you leave out?
- **Architecture decisions.** What are the pieces, why those pieces, and what did you rule out?

You should be able to speak to both.

Use AI tools. We do, all day. We expect you to use them to design, build, test and everything in between. But the decisions are yours. We will ask you about them, and you should be able to defend them.

We will also change things on you. What if the shop worked a little differently than what we gave you? What if the data did? We want to hear how you think about what you would keep, what you would change, and why.

Have fun with it. If you have questions, just reach out.

Tyler and Arshaan

*Corvane and everyone in it are invented.*
