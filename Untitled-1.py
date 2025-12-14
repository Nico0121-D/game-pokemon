class WindowedQueueIterator:
    def __init__(self, windowed_list):
        self.windowed_list = windowed_list
        self.index = 0
 
    def __next__(self):
        res=[]
        for i in range(self.index, min(self.index + self.windowed_list.window_size, len(self.windowed_list.data))):
            res.append(self.windowed_list.data[i])
        self.index=min(self.index + self.windowed_list.window_size, len(self.windowed_list.data))
        return res
 
 
class WindowedQueue:
    def __init__(self, window_size=2):
        self.data = list()
        self.set_window_size(window_size)  
 
    def set_window_size(self, window_size):
        self.window_size = window_size
 
    def __len__(self):
        return len(self.data)//self.window_size + (1 if len(self.data) % self.window_size != 0 else 0)
    def __iter__(self):
        return WindowedQueueIterator(self)
 
    def insert(self, ID):
        self.data.append(ID)
 
    def serve(self):
        if len(self.data)==0:
            return None
        served_window=self.data[:min(self.window_size, len(self.data))]
        self.data=self.data[min(self.window_size, len(self.data)):]
        return served_window
 
num_ops = int(input())
wl = WindowedQueue()
 
for i in range(num_ops):
    op = input().split()
 
    if op[0] == "INSERT":
        ID = int(op[1])
        wl.insert(ID)
    elif op[0] == "SERVE":
        served = wl.serve()
        if served != None:
            print(f"Serve customers: {served}")
        else:
            print("No customer to be served")
    elif op[0] == "LEN":
        print(len(wl))
    elif op[0] == "SET_WIN_SIZE":
        S = int(op[1])
        wl.set_window_size(S)
    elif op[0] == "SHOW_QUEUE":
        k = int(op[1])
        it = iter(wl)
        for _ in range(k):
            if _ == k - 1:
                print(next(it))
            else:
                print(next(it), end=',')