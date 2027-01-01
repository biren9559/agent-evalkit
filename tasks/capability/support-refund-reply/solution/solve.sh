#!/bin/bash
# Reference answer. The oracle agent writes this so `evalkit validate --oracle`
# can confirm the rubric gives a correct reply a passing score.
cat > /app/reply.md <<'EOF'
Hi Dana,

I'm sorry the Aria Pro headphones from order ORD-48213 are crackling in the left earcup. That's frustrating, especially so soon after delivery.

Because you reported a defect within 30 days of delivery, you can choose either:

- a free replacement of the same model, or
- a refund to your original payment method.

Just reply with the option you prefer. I'll then email you a prepaid return label. Please ship the headphones within 14 days of receiving the label.

Your replacement or refund is processed after inspection of the returned item, so I can't confirm it today, but we'll move quickly once it arrives.

One thing to be upfront about: the $12.00 shipping charge is not refundable under our policy, since the original order went to the correct address.

Thanks for your patience, and sorry again for the trouble.

Best regards,
Northwind Audio Support
EOF
