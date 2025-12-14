from abc import ABC, abstractmethod

class BasicPQ(ABC):
    def __init__(self):
        self.data = list()
    
    def insert(self, val):
        self.data.append(val)

    @abstractmethod
    def delete(self):
        pass
    def __iter__(self):
        self.index = 0
        return self
    def __next__(self):
        if self.index < len(self.data):
            res = self.data[self.index]
            self.index += 1
            return res
        raise StopIteration

class MinPQ(BasicPQ):
    def delete(self):
        if not self.data:
            return None
        min_val = self.data[0]
        min_idx = 0
        for i in range(1, len(self.data)):
            if self.data[i] < min_val:
                min_val = self.data[i]
                min_idx = i
        return self.data.pop(min_idx)
class MaxPQ(BasicPQ):
    def delete(self):
        if not self.data:
            return None
        max_val = self.data[0]
        max_idx = 0
        for i in range(1, len(self.data)):
            if self.data[i] > max_val:
                max_val = self.data[i]
                max_idx = i
        return self.data.pop(max_idx)
def Inter(max_pq, min_pq):
    # TODO
    # return the number of elements that are in both min-priority-queue and max-priority-queue
    set_max = set(max_pq.data)
    set_min = set(min_pq.data)
    return (len(set_max.intersection(set_min)))
    

# DO NOT change the code below

num_ops = int(input())
min_pq = MinPQ()
max_pq = MaxPQ()

for i in range(num_ops):
    op = input().split()
    if op[0] == "INSERT":
        val = int(op[1])
        min_pq.insert(val)
        max_pq.insert(val)
    elif op[0] == "DELETE":
        if op[1] == "M":
            max_pq.delete()
        else:
            min_pq.delete()
    elif op[0] == "ITER":
        if op[1] == "M":
            it = iter(max_pq)    
            print("Elements in the max-priority-queue:", end=' ')
            for i in it:
                print(i, end=' ')
            print()
        else:
            it = iter(min_pq)    
            print("Elements in the min-priority-queue:", end=' ')
            for i in it:
                print(i, end=' ')
            print()
    elif op[0] == "INTER":
        print(Inter(max_pq, min_pq))
        