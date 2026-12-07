"""Separate robust AR(2) transitions from the joins between reference recordings."""
from hashlib import sha256
import json
import numpy as np
from sklearn.linear_model import HuberRegressor
from core.errors import DomainError


def fit(references):
    pairs=[]
    output=[]
    for record in references:
        rates=record["rate_words_sec"]
        for a,b,c in zip(rates,rates[1:],rates[2:]):
            pairs.append([a,b])
            output.append(c)
    if len(pairs)<20 or len(references)<2:
        raise DomainError(409,"At least two independent takes and 20 autoregressive observations are required")
    estimator=HuberRegressor(epsilon=1.35,max_iter=500).fit(pairs,output)
    residual=np.array(output)-estimator.predict(pairs)
    center=np.median(residual)
    robust_spread=1.4826*np.median(np.abs(residual-center))
    limit=max(.50,float(3.2*robust_spread))
    digest=sha256(json.dumps(references,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return estimator,limit,len(pairs),digest


def inspect(estimator,window_rates,limit):
    for position in range(2,len(window_rates)):
        predicted=float(estimator.predict([window_rates[position-2:position]])[0])
        actual=window_rates[position]
        error=actual-predicted
        yield position+1,round(predicted,6),round(actual,6),round(error,6),abs(error)>limit
