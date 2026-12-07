# Key-Value Database

For this project, I used Python to create a key-value
database that runs in the terminal. The program stores data
using a list instead of a dictionary. Data is saved to a
file called data.db so it can stilll be accessed after
closing and restarting the program.

## How to Run

Run the following command in the terminal:

```bash
python main.py
```

Here is an example example of how to use the database:

```
SET course Networking
GET course
SET course Capstone
GET course
EXIT
```

## Supported Commands

- SET, GET, EXIT
- DEL, EXISTS
- MSET, MGET
- EXPIRE, TTL
- RANGE
- BEGIN, COMMIT, ABORT
- HSET, HGET, HGETALL
- LPUSH, RPUSH, LRANGE
- INCR, DECR
- FLUSHDB

## Testing

To run the test cases:

```bash
python -m unittest discover -v
```

To check the code for linting errors:

```bash
python -m pip install ruff
python -m ruff check .
```