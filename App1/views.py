from django.shortcuts import render

# Create your views here.
def home(request):
    return render(request, 'home/index.html')
def contact_us(request):
    if request.method == 'GET':
        name = request.GET.get('name')
        email = request.GET.get('email')
        message = request.GET.get('message')
        print(name, email, message)
    return render(request, 'contact_us/contact.html',{'name': name,'email': email,'message': message})